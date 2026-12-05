//! Reviewed, transactional imports of CVAT task annotation JSON. No remote writes occur here.
use std::collections::{BTreeMap, BTreeSet};
use std::io::Read;

use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

use crate::migration::{has_class_mappings, has_sync, upgrade_to_sync};
use crate::{Result, Workspace};

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CvatFrameMapping {
    pub frame: u32,
    pub media_id: String,
    pub sha256: String,
    pub width: u32,
    pub height: u32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CvatSnapshot {
    pub format_version: u32,
    pub server: String,
    pub task_id: u64,
    pub project_id: String,
    pub frames: Vec<CvatFrameMapping>,
    pub labels: BTreeMap<u64, String>,
    /// Complete response from GET /api/tasks/{id}/annotations, including unsupported objects.
    pub annotations: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SyncAnnotation {
    pub id: String,
    pub class_id: String,
    pub kind: String,
    pub points: Vec<f64>,
    pub model_generated: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SyncDecision {
    Import,
    KeepLocal,
    Unchanged,
    Conflict,
    Unsupported,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SyncResolution {
    Local,
    Remote,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FrameReview {
    pub frame: u32,
    pub media_id: String,
    pub baseline: Vec<SyncAnnotation>,
    pub local: Vec<SyncAnnotation>,
    pub incoming: Vec<SyncAnnotation>,
    pub decision: SyncDecision,
    pub resolution: Option<SyncResolution>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SyncWarning {
    pub path: String,
    pub frame: Option<u32>,
    pub reason: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CvatSyncPlan {
    snapshot: CvatSnapshot,
    fingerprint: String,
    base_revision: u64,
    pub frames: Vec<FrameReview>,
    pub unsupported: Vec<SyncWarning>,
}

#[derive(Debug, Serialize)]
pub struct CvatSyncResult {
    pub revision_id: String,
    pub changed_frames: usize,
    pub blocked_frames: usize,
    pub already_imported: bool,
}

#[derive(Serialize, Deserialize, PartialEq)]
struct Mapping {
    project: String,
    frames: Vec<CvatFrameMapping>,
    labels: BTreeMap<u64, String>,
}

impl Workspace {
    /// Retrieves the preserved input for inspection or a new review without changing its revision.
    pub fn cvat_sync_revision(&self, revision_id: &str) -> Result<CvatSnapshot> {
        if !has_sync(&self.db)? {
            return Err("This workspace has no CVAT sync history.".into());
        }
        let (source, digest): (String, String) = self
            .db
            .query_row(
                "SELECT source_json,source_sha256 FROM cvat_sync_revisions WHERE id=?1",
                [revision_id],
                |row| Ok((row.get(0)?, row.get(1)?)),
            )
            .optional()?
            .ok_or("The CVAT sync revision does not exist.")?;
        if hash(source.as_bytes()) != digest {
            return Err("The preserved CVAT source failed its checksum check.".into());
        }
        Ok(serde_json::from_str(&source)?)
    }

    /// Captures the three-way comparison without creating tables or changing the catalog.
    pub fn review_cvat_sync(&self, snapshot: &CvatSnapshot) -> Result<CvatSyncPlan> {
        if !self.can_edit_projects()? {
            return Err("Open a writable Rust workspace to import CVAT annotations.".into());
        }
        let tx = self.db.unchecked_transaction()?;
        let plan = review(self, &tx, snapshot)?;
        tx.commit()?;
        Ok(plan)
    }

    /// Rechecks the reviewed state inside a write transaction and commits data and provenance together.
    pub fn apply_cvat_sync(&self, plan: &CvatSyncPlan) -> Result<CvatSyncResult> {
        let mut db = self.project_writer()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let mut current = review(self, &tx, &plan.snapshot)?;
        if current.frames.len() != plan.frames.len() {
            return Err("The sync inputs changed. Review this snapshot again.".into());
        }
        for (actual, expected) in plan.frames.iter().zip(&mut current.frames) {
            if expected.decision == SyncDecision::Conflict {
                if actual.resolution.is_none() {
                    return Err(format!(
                        "Resolve the conflict on frame {} before importing.",
                        actual.frame
                    )
                    .into());
                }
            } else if actual.resolution.is_some() {
                return Err("Only conflicting frames accept an explicit resolution.".into());
            }
            expected.resolution = actual.resolution;
        }
        if current != *plan {
            return Err("The sync inputs or catalog changed. Review this snapshot again.".into());
        }
        upgrade_to_sync(&tx)?;
        let binding = binding_id(&plan.snapshot)?;
        let source = serde_json::to_string(&plan.snapshot)?;
        let source_digest = hash(source.as_bytes());
        let latest: Option<(String, String)> = tx.query_row(
            "SELECT id,source_sha256 FROM cvat_sync_revisions WHERE binding_id=?1 ORDER BY ordinal DESC LIMIT 1",
            [&binding], |row| Ok((row.get(0)?, row.get(1)?)),
        ).optional()?;
        let mut changed_frames = 0;
        let mut baseline_changes = 0;
        for frame in &plan.frames {
            let import = frame.decision == SyncDecision::Import
                || (frame.decision == SyncDecision::Conflict
                    && frame.resolution == Some(SyncResolution::Remote));
            if import && !equivalent(&frame.local, &frame.incoming) {
                write_annotations(&tx, frame)?;
                changed_frames += 1;
            }
            if frame.decision != SyncDecision::Unsupported
                && (import || equivalent(&frame.local, &frame.incoming))
            {
                baseline_changes += usize::from(!equivalent(&frame.baseline, &frame.incoming));
            }
        }
        let blocked_frames = plan
            .frames
            .iter()
            .filter(|frame| frame.decision == SyncDecision::Unsupported)
            .count();
        if changed_frames == 0 && baseline_changes == 0 {
            if let Some((id, digest)) = &latest {
                if *digest == source_digest {
                    tx.commit()?;
                    return Ok(CvatSyncResult {
                        revision_id: id.clone(),
                        changed_frames,
                        blocked_frames,
                        already_imported: true,
                    });
                }
            }
        }
        let mapping = mapping(&plan.snapshot);
        tx.execute(
            "INSERT INTO cvat_sync_bindings (id,project_id,server,task_id,mapping,revision)
             VALUES (?1,?2,?3,?4,?5,0) ON CONFLICT(id) DO NOTHING",
            params![
                binding,
                plan.snapshot.project_id,
                plan.snapshot.server,
                plan.snapshot.task_id,
                serde_json::to_string(&mapping)?
            ],
        )?;
        for frame in &plan.frames {
            let accepted = matches!(
                frame.decision,
                SyncDecision::Import | SyncDecision::Unchanged
            ) || frame.resolution == Some(SyncResolution::Remote);
            if accepted {
                tx.execute(
                    "INSERT INTO cvat_sync_baselines (id,binding_id,media_id,annotations) VALUES (?1,?2,?3,?4)
                     ON CONFLICT(binding_id,media_id) DO UPDATE SET annotations=excluded.annotations",
                    params![hash(format!("{binding}:{}", frame.media_id).as_bytes()), binding, frame.media_id, serde_json::to_string(&frame.incoming)?],
                )?;
            }
        }
        tx.execute(
            "UPDATE cvat_sync_bindings SET revision=revision+1 WHERE id=?1",
            [&binding],
        )?;
        let id: String = tx.query_row("SELECT lower(hex(randomblob(16)))", [], |row| row.get(0))?;
        tx.execute(
            "INSERT INTO cvat_sync_revisions (id,binding_id,ordinal,source_sha256,source_json,review_json,created_at)
             SELECT ?1,id,revision,?2,?3,?4,CURRENT_TIMESTAMP FROM cvat_sync_bindings WHERE id=?5",
            params![id, source_digest, source, serde_json::to_string(plan)?, binding],
        )?;
        tx.commit()?;
        Ok(CvatSyncResult {
            revision_id: id,
            changed_frames,
            blocked_frames,
            already_imported: false,
        })
    }
}

fn mapping(snapshot: &CvatSnapshot) -> Mapping {
    Mapping {
        project: snapshot.project_id.clone(),
        frames: snapshot.frames.clone(),
        labels: snapshot.labels.clone(),
    }
}

fn binding_id(snapshot: &CvatSnapshot) -> Result<String> {
    Ok(hash(&serde_json::to_vec(&(
        &snapshot.server,
        snapshot.task_id,
    ))?))
}

fn hash(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn review(workspace: &Workspace, db: &Connection, input: &CvatSnapshot) -> Result<CvatSyncPlan> {
    let mut snapshot = input.clone();
    snapshot.server = super::canonical_server_url(&snapshot.server)?;
    snapshot.frames.sort_by_key(|frame| frame.frame);
    if snapshot.format_version != 1
        || snapshot.task_id == 0
        || snapshot.task_id > i64::MAX as u64
        || snapshot.frames.is_empty()
        || snapshot.frames.len() > 100
        || snapshot.labels.is_empty()
        || serde_json::to_vec(&snapshot)?.len() > 8 * 1024 * 1024
    {
        return Err(
            "Use snapshot format 1, a positive task ID, 1–100 frames, and a payload up to 8 MiB."
                .into(),
        );
    }
    let mut class_ids = BTreeSet::new();
    for (label, class) in &snapshot.labels {
        if *label == 0 || !class_ids.insert(class) {
            return Err("Map each CVAT label to a distinct active workspace class.".into());
        }
        crate::class_mappings::active_class(
            db,
            &snapshot.project_id,
            class,
            has_class_mappings(db)?,
        )?;
    }
    let binding = binding_id(&snapshot)?;
    let mut revision = 0;
    if has_sync(db)? {
        if let Some((saved, ordinal)) = db
            .query_row(
                "SELECT mapping,revision FROM cvat_sync_bindings WHERE id=?1",
                [&binding],
                |row| Ok((row.get::<_, String>(0)?, row.get::<_, u64>(1)?)),
            )
            .optional()?
        {
            if serde_json::from_str::<Mapping>(&saved)? != mapping(&snapshot) {
                return Err("This CVAT task already has a different media or class mapping. Keep the original mapping.".into());
            }
            revision = ordinal;
        }
    }
    let mut frames = BTreeMap::new();
    let mut media_ids = BTreeSet::new();
    for frame in &snapshot.frames {
        if frames.insert(frame.frame, frame).is_some() || !media_ids.insert(&frame.media_id) {
            return Err("Frame and media mappings must be one-to-one.".into());
        }
        let (project, path, width, height): (String, String, Option<u32>, Option<u32>) = db.query_row(
            "SELECT project_id,file_path,width,height FROM media_assets WHERE id=?1 AND mime_type LIKE 'image/%'",
            [&frame.media_id], |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?, row.get(3)?)),
        )?;
        if project != snapshot.project_id
            || frame.width == 0
            || frame.height == 0
            || width != Some(frame.width)
            || height != Some(frame.height)
        {
            return Err("Mapped frames must match the project's image dimensions.".into());
        }
        let mut source = std::fs::File::open(workspace.asset_path(std::path::Path::new(&path))?)?;
        let mut sha = Sha256::new();
        let mut buffer = [0u8; 64 * 1024];
        loop {
            let count = source.read(&mut buffer)?;
            if count == 0 {
                break;
            }
            sha.update(&buffer[..count]);
        }
        if frame.sha256 != format!("{:x}", sha.finalize()) {
            return Err(format!(
                "Image checksum changed for frame {}. Review the frame mapping.",
                frame.frame
            )
            .into());
        }
    }
    let (incoming, unsupported) = decode_remote(&snapshot, &frames, &binding)?;
    if revision > 0 {
        let previous: String = db.query_row(
            "SELECT source_json FROM cvat_sync_revisions WHERE binding_id=?1 ORDER BY ordinal DESC LIMIT 1",
            [&binding], |row| row.get(0),
        )?;
        let previous: CvatSnapshot = serde_json::from_str(&previous)?;
        if snapshot.annotations["version"].as_u64() < previous.annotations["version"].as_u64() {
            return Err("This CVAT payload is older than the last imported source. Export a fresh task snapshot.".into());
        }
    }
    let mut reviews = Vec::new();
    for frame in &snapshot.frames {
        let local = read_annotations(db, frame)?;
        let baseline: Vec<SyncAnnotation> = if revision > 0 {
            let encoded: Option<String> = db.query_row(
                "SELECT annotations FROM cvat_sync_baselines WHERE binding_id=?1 AND media_id=?2",
                params![binding, frame.media_id], |row| row.get(0),
            ).optional()?;
            encoded
                .map(|data| serde_json::from_str(&data))
                .transpose()?
                .unwrap_or_default()
        } else {
            Vec::new()
        };
        let incoming = incoming.get(&frame.frame).cloned().unwrap_or_default();
        let blocked = unsupported
            .iter()
            .any(|warning| warning.frame.is_none_or(|number| number == frame.frame));
        let decision = if blocked {
            SyncDecision::Unsupported
        } else if equivalent(&local, &incoming) {
            SyncDecision::Unchanged
        } else if equivalent(&local, &baseline) {
            SyncDecision::Import
        } else if equivalent(&incoming, &baseline) {
            SyncDecision::KeepLocal
        } else {
            SyncDecision::Conflict
        };
        reviews.push(FrameReview {
            frame: frame.frame,
            media_id: frame.media_id.clone(),
            baseline,
            local,
            incoming,
            decision,
            resolution: None,
        });
    }
    let fingerprint = hash(&serde_json::to_vec(&(
        &snapshot,
        revision,
        &reviews,
        &unsupported,
    ))?);
    Ok(CvatSyncPlan {
        snapshot,
        fingerprint,
        base_revision: revision,
        frames: reviews,
        unsupported,
    })
}

fn array<'a>(value: &'a Value, key: &str) -> Result<&'a Vec<Value>> {
    value
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| format!("CVAT {key} must be an explicit array.").into())
}

type FrameAnnotations = BTreeMap<u32, Vec<SyncAnnotation>>;

fn decode_remote(
    snapshot: &CvatSnapshot,
    frames: &BTreeMap<u32, &CvatFrameMapping>,
    binding: &str,
) -> Result<(FrameAnnotations, Vec<SyncWarning>)> {
    if snapshot
        .annotations
        .get("version")
        .and_then(Value::as_u64)
        .is_none()
    {
        return Err("The CVAT annotation payload must contain its version.".into());
    }
    let mut warnings = Vec::new();
    for key in ["tags", "tracks", "intervals"] {
        if key == "intervals" && snapshot.annotations.get(key).is_none() {
            continue;
        }
        if !array(&snapshot.annotations, key)?.is_empty() {
            warnings.push(SyncWarning {
                path: format!("/{key}"),
                frame: None,
                reason: format!(
                    "{key} are preserved in source JSON. Import is blocked for this snapshot."
                ),
            });
        }
    }
    let mut seen = BTreeSet::new();
    let mut output: BTreeMap<u32, Vec<SyncAnnotation>> = BTreeMap::new();
    for (index, shape) in array(&snapshot.annotations, "shapes")?.iter().enumerate() {
        let id = shape
            .get("id")
            .and_then(Value::as_u64)
            .filter(|id| *id > 0)
            .ok_or("Every CVAT shape needs a positive server ID.")?;
        if !seen.insert(id) {
            return Err("The CVAT payload contains duplicate shape IDs.".into());
        }
        let frame = shape
            .get("frame")
            .and_then(Value::as_u64)
            .and_then(|number| u32::try_from(number).ok())
            .ok_or("Invalid CVAT frame number.")?;
        let bounds = frames
            .get(&frame)
            .ok_or("A CVAT shape refers to an unmapped frame.")?;
        let label = shape
            .get("label_id")
            .and_then(Value::as_u64)
            .ok_or("A CVAT shape is missing its label ID.")?;
        let class = snapshot
            .labels
            .get(&label)
            .ok_or("A CVAT shape refers to an unmapped label.")?;
        let kind = match shape.get("type").and_then(Value::as_str) {
            Some("rectangle") => "box",
            Some("polygon") => "polygon",
            _ => "unsupported",
        };
        let unsupported = kind == "unsupported"
            || shape
                .get("rotation")
                .is_some_and(|value| value.as_f64() != Some(0.0))
            || ["occluded", "outside"].iter().any(|key| {
                shape
                    .get(key)
                    .is_some_and(|value| value.as_bool() != Some(false))
            })
            || ["attributes", "elements"].iter().any(|key| {
                shape
                    .get(key)
                    .is_some_and(|value| value.as_array().is_none_or(|list| !list.is_empty()))
            })
            || ["group", "z_order"].iter().any(|key| {
                shape
                    .get(key)
                    .is_some_and(|value| !value.is_null() && value.as_i64() != Some(0))
            });
        if unsupported {
            warnings.push(SyncWarning { path: format!("/shapes/{index}"), frame: Some(frame),
                reason: "Unsupported geometry or metadata is preserved in source JSON. This frame is not imported.".into() });
            continue;
        }
        let points = array(shape, "points")?
            .iter()
            .map(|value| {
                value
                    .as_f64()
                    .ok_or_else(|| "CVAT coordinates must be finite numbers.".into())
            })
            .collect::<Result<Vec<f64>>>()?;
        validate_points(kind, &points, bounds)?;
        output.entry(frame).or_default().push(SyncAnnotation {
            id: format!("cvat-{binding}-{id}"),
            class_id: class.clone(),
            kind: kind.into(),
            points,
            model_generated: matches!(
                shape.get("source").and_then(Value::as_str),
                Some("auto" | "semi-auto")
            ),
        });
    }
    for annotations in output.values_mut() {
        annotations.sort_by(|a, b| a.id.cmp(&b.id));
    }
    Ok((output, warnings))
}

fn validate_points(kind: &str, points: &[f64], frame: &CvatFrameMapping) -> Result<()> {
    let valid = points.len().is_multiple_of(2)
        && points.as_chunks::<2>().0.iter().all(|pair| {
            pair[0].is_finite()
                && pair[1].is_finite()
                && pair[0] >= 0.0
                && pair[1] >= 0.0
                && pair[0] <= f64::from(frame.width)
                && pair[1] <= f64::from(frame.height)
        });
    if !valid {
        return Err("Annotation coordinates are invalid or outside the mapped image.".into());
    }
    if kind == "box" {
        if points.len() != 4 || points[2] <= points[0] || points[3] <= points[1] {
            return Err("A box needs two ordered corners with positive width and height.".into());
        }
    } else {
        if points.len() < 6 {
            return Err("A polygon needs at least three vertices.".into());
        }
        let mut vertices = BTreeSet::new();
        let bits = |number: f64| if number == 0.0 { 0 } else { number.to_bits() };
        if !points
            .as_chunks::<2>().0.iter()
            .all(|pair| vertices.insert((bits(pair[0]), bits(pair[1]))))
            || polygon_area(points) == 0.0
        {
            return Err("A polygon needs distinct vertices and positive area.".into());
        }
    }
    Ok(())
}

fn polygon_area(points: &[f64]) -> f64 {
    let pairs = points.as_chunks::<2>().0;
    pairs
        .iter()
        .enumerate()
        .map(|(index, pair)| {
            let next = pairs[(index + 1) % pairs.len()];
            pair[0] * next[1] - next[0] * pair[1]
        })
        .sum::<f64>()
        .abs()
        / 2.0
}

fn read_annotations(db: &Connection, frame: &CvatFrameMapping) -> Result<Vec<SyncAnnotation>> {
    let mut query = db.prepare("SELECT id,project_class_id,annotation_type,coordinates,bbox,is_model_generated FROM annotations WHERE media_id=?1 ORDER BY id")?;
    let mut rows = query.query([&frame.media_id])?;
    let mut output = Vec::new();
    while let Some(row) = rows.next()? {
        let kind: String = row.get(2)?;
        let coordinates: Value = serde_json::from_str(&row.get::<_, String>(3)?)?;
        let bbox: Value = serde_json::from_str(&row.get::<_, String>(4)?)?;
        let points =
            match kind.as_str() {
                "box" => {
                    let number = |key| {
                        bbox.get(key)
                            .and_then(Value::as_f64)
                            .ok_or("Invalid local box geometry.")
                    };
                    let (x, y) = (number("x")?, number("y")?);
                    vec![x, y, x + number("w")?, y + number("h")?]
                }
                "polygon" => {
                    let mut points = Vec::new();
                    for vertex in array(&coordinates, "points")? {
                        if let Some(pair) = vertex.as_array().filter(|pair| pair.len() == 2) {
                            points.extend(
                                pair.iter()
                                    .map(|value| {
                                        value.as_f64().ok_or("Invalid local polygon geometry.")
                                    })
                                    .collect::<std::result::Result<Vec<_>, _>>()?,
                            );
                        } else {
                            for key in ["x", "y"] {
                                points.push(
                                    vertex
                                        .get(key)
                                        .and_then(Value::as_f64)
                                        .ok_or("Invalid local polygon geometry.")?,
                                );
                            }
                        }
                    }
                    points
                }
                _ => return Err(
                    "The local frame has unsupported annotations. Resolve them before importing."
                        .into(),
                ),
            };
        validate_points(&kind, &points, frame)?;
        output.push(SyncAnnotation {
            id: row.get(0)?,
            class_id: row.get(1)?,
            kind,
            points,
            model_generated: row.get(5)?,
        });
    }
    Ok(output)
}

fn write_annotations(db: &Connection, frame: &FrameReview) -> Result<()> {
    for annotation in &frame.local {
        if !frame
            .incoming
            .iter()
            .any(|incoming| incoming.id == annotation.id)
        {
            db.execute(
                "DELETE FROM annotations WHERE id=?1 AND media_id=?2",
                params![annotation.id, frame.media_id],
            )?;
        }
    }
    for annotation in &frame.incoming {
        if frame.local.iter().any(|local| {
            equivalent(
                std::slice::from_ref(local),
                std::slice::from_ref(annotation),
            )
        }) {
            continue;
        }
        let points = &annotation.points;
        let (coordinates, bbox, area) = if annotation.kind == "box" {
            (
                json!({}),
                json!({"x":points[0],"y":points[1],"w":points[2]-points[0],"h":points[3]-points[1]}),
                (points[2] - points[0]) * (points[3] - points[1]),
            )
        } else {
            (
                json!({"points":points.as_chunks::<2>().0}),
                json!({}),
                polygon_area(points),
            )
        };
        let changed = db.execute(
            "INSERT INTO annotations (id,media_id,project_class_id,annotation_type,coordinates,bbox,area,is_model_generated,created_at,updated_at)
             VALUES (?1,?2,?3,?4,?5,?6,?7,?8,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)
             ON CONFLICT(id) DO UPDATE SET project_class_id=excluded.project_class_id,annotation_type=excluded.annotation_type,
                 coordinates=excluded.coordinates,bbox=excluded.bbox,area=excluded.area,is_model_generated=excluded.is_model_generated,
                 updated_at=excluded.updated_at WHERE annotations.media_id=excluded.media_id",
            params![annotation.id, frame.media_id, annotation.class_id, annotation.kind, coordinates.to_string(), bbox.to_string(), area, annotation.model_generated],
        )?;
        if changed != 1 {
            return Err("An annotation ID belongs to another image. Nothing was imported.".into());
        }
    }
    db.execute(
        "UPDATE media_assets SET annotation_status=?1 WHERE id=?2",
        params![
            if frame.incoming.is_empty() {
                "unannotated"
            } else {
                "in_progress"
            },
            frame.media_id
        ],
    )?;
    Ok(())
}

// Ignore sub-micro-pixel arithmetic noise from converting x/y/w/h boxes back to corner points.
fn equivalent(left: &[SyncAnnotation], right: &[SyncAnnotation]) -> bool {
    left.len() == right.len()
        && left.iter().zip(right).all(|(a, b)| {
            a.id == b.id
                && a.class_id == b.class_id
                && a.kind == b.kind
                && a.model_generated == b.model_generated
                && a.points.len() == b.points.len()
                && a.points
                    .iter()
                    .zip(&b.points)
                    .all(|(x, y)| (x - y).abs() <= 0.000_001)
        })
}

#[cfg(test)]
mod tests;
