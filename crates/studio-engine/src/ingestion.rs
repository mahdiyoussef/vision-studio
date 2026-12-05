use std::fs::{self, File, FileType};
use std::io::{self, BufRead, BufReader, Read, Seek};
use std::path::{Component, Path, PathBuf};

use image::{metadata::Orientation, DynamicImage, ImageDecoder, ImageFormat, ImageReader};
use serde::Serialize;
use zip::ZipArchive;

use crate::{image_limits, migration::copy_and_digest, Result};

mod apply;
pub use apply::{ImportReport, ImportResult};

const MAX_SOURCE_BYTES: u64 = 256 * 1024 * 1024;

#[derive(Debug)]
pub struct MediaImportPlan {
    source: PathBuf,
    archive: bool,
    scan: MediaScan,
}

impl MediaImportPlan {
    pub fn scan(&self) -> &MediaScan {
        &self.scan
    }
}

#[derive(Debug, Serialize)]
pub struct MediaScan {
    pub entries: Vec<MediaCandidate>,
}

#[derive(Debug, Serialize)]
pub struct MediaCandidate {
    pub relative_path: String,
    #[serde(flatten)]
    pub outcome: MediaScanOutcome,
}

#[derive(Debug, Serialize)]
#[serde(tag = "outcome", rename_all = "snake_case")]
pub enum MediaScanOutcome {
    Ready {
        sha256: String,
        byte_count: u64,
        mime_type: &'static str,
        width: u32,
        height: u32,
        exif_orientation: u8,
    },
    Skipped {
        reason: &'static str,
    },
    Error {
        detail: String,
    },
}

/// Examines a folder without changing it or writing to a workspace.
pub fn scan_media_folder(root: &Path) -> Result<MediaScan> {
    scan_folder(&root.canonicalize()?, &mut || false)
}

/// Produces an import plan for a folder or ZIP archive without writing to a workspace.
pub fn prepare_media_import(
    source: &Path,
    mut cancelled: impl FnMut() -> bool,
) -> Result<MediaImportPlan> {
    let source = source.canonicalize()?;
    let archive = source.is_file();
    let scan = if archive {
        scan_archive(&source, &mut cancelled)?
    } else {
        scan_folder(&source, &mut cancelled)?
    };
    Ok(MediaImportPlan {
        source,
        archive,
        scan,
    })
}

fn scan_folder(root: &Path, cancelled: &mut impl FnMut() -> bool) -> Result<MediaScan> {
    let mut stack = vec![PathBuf::new()];
    let mut entries = Vec::new();
    while let Some(directory) = stack.pop() {
        check_cancelled(cancelled)?;
        let children = match fs::read_dir(root.join(&directory)) {
            Ok(children) => children,
            Err(error) if directory.as_os_str().is_empty() => return Err(error.into()),
            Err(error) => {
                entries.push(candidate(&directory, Err(error.into())));
                continue;
            }
        };
        for item in children {
            check_cancelled(cancelled)?;
            let item = match item {
                Ok(item) => item,
                Err(error) => {
                    entries.push(candidate(&directory, Err(error.into())));
                    continue;
                }
            };
            let relative = directory.join(item.file_name());
            let outcome = if relative.to_str().is_none() {
                Err("This file name cannot be represented in the import manifest.".into())
            } else {
                match item.file_type() {
                    Ok(kind) if kind.is_dir() => {
                        stack.push(relative);
                        continue;
                    }
                    Ok(kind) => inspect_entry(&item.path(), kind),
                    Err(error) => Err(error.into()),
                }
            };
            entries.push(candidate(&relative, outcome));
        }
    }
    entries.sort_by(|first, second| first.relative_path.cmp(&second.relative_path));
    Ok(MediaScan { entries })
}

fn inspect_entry(path: &Path, kind: FileType) -> Result<MediaScanOutcome> {
    if kind.is_file() {
        return inspect_image(path);
    }
    let reason = if kind.is_symlink() {
        "Symbolic links are skipped."
    } else {
        "Not a regular file."
    };
    Ok(MediaScanOutcome::Skipped { reason })
}

fn candidate(relative: &Path, result: Result<MediaScanOutcome>) -> MediaCandidate {
    let relative_path = if relative.as_os_str().is_empty() {
        ".".into()
    } else {
        relative.to_string_lossy().into_owned()
    };
    let outcome = result.unwrap_or_else(|error| MediaScanOutcome::Error {
        detail: error.to_string(),
    });
    MediaCandidate {
        relative_path,
        outcome,
    }
}

fn check_cancelled(cancelled: &mut impl FnMut() -> bool) -> Result<()> {
    if cancelled() {
        return Err("Media scan cancelled.".into());
    }
    Ok(())
}

fn open_archive(source: &Path) -> Result<ZipArchive<File>> {
    let archive = ZipArchive::new(File::open(source)?)
        .map_err(|error| format!("Could not open the ZIP archive: {error}"))?;
    if archive.has_duplicate_names() {
        return Err(
            "The ZIP archive has duplicate file names. Use unique paths and scan again.".into(),
        );
    }
    Ok(archive)
}

fn scan_archive(source: &Path, cancelled: &mut impl FnMut() -> bool) -> Result<MediaScan> {
    let mut archive = open_archive(source)?;
    let mut entries = Vec::new();
    for index in 0..archive.len() {
        check_cancelled(cancelled)?;
        let mut entry = match archive.by_index(index) {
            Ok(entry) => entry,
            Err(error) => {
                entries.push(candidate(
                    Path::new(&format!("ZIP entry {}", index + 1)),
                    Err(error.into()),
                ));
                continue;
            }
        };
        if entry.is_dir() {
            continue;
        }
        let name = match entry.name() {
            Ok(name) => name.into_owned(),
            Err(error) => {
                entries.push(candidate(
                    Path::new(&format!("ZIP entry {}", index + 1)),
                    Err(error.into()),
                ));
                continue;
            }
        };
        let path = Path::new(&name);
        let outcome = if entry.is_symlink() {
            Ok(MediaScanOutcome::Skipped {
                reason: "Symbolic links are skipped.",
            })
        } else if !safe_archive_path(&name) {
            Err("ZIP entry has an unsafe or ambiguous path.".into())
        } else {
            (|| {
                let mut spool = tempfile::tempfile()?;
                spool_source(&mut entry, &mut spool)?;
                inspect_image_file(&mut spool, path)
            })()
        };
        entries.push(candidate(path, outcome));
    }
    entries.sort_by(|first, second| first.relative_path.cmp(&second.relative_path));
    Ok(MediaScan { entries })
}

fn safe_archive_path(name: &str) -> bool {
    !name.is_empty()
        && !name.contains(['\\', ':', '\0'])
        && name.split('/').all(|part| !matches!(part, "" | "." | ".."))
}

fn spool_source(input: impl Read, output: &mut File) -> Result<(String, u64)> {
    let (digest, count) = copy_and_digest(input.take(MAX_SOURCE_BYTES + 1), &mut *output)?;
    if count > MAX_SOURCE_BYTES {
        return Err("This file exceeds the 256 MiB import limit.".into());
    }
    output.rewind()?;
    Ok((digest, count))
}

fn inspect_image(path: &Path) -> Result<MediaScanOutcome> {
    inspect_image_file(&mut File::open(path)?, path)
}

fn inspect_image_file(file: &mut File, path: &Path) -> Result<MediaScanOutcome> {
    if file.metadata()?.len() > MAX_SOURCE_BYTES {
        return Err("This file exceeds the 256 MiB import limit.".into());
    }
    let Some(decoded) = decode_image(BufReader::new(&mut *file), path)? else {
        return Ok(MediaScanOutcome::Skipped {
            reason: "Unsupported file format.",
        });
    };
    let (width, height) = decoded.oriented_dimensions();
    let mime_type = decoded.format.to_mime_type();
    let exif_orientation = decoded.orientation.to_exif();
    drop(decoded);
    file.rewind()?;
    let (sha256, byte_count) = copy_and_digest(file, io::sink())?;
    Ok(MediaScanOutcome::Ready {
        sha256,
        byte_count,
        mime_type,
        width,
        height,
        exif_orientation,
    })
}

struct DecodedImage {
    image: DynamicImage,
    format: ImageFormat,
    orientation: Orientation,
}

impl DecodedImage {
    fn oriented_dimensions(&self) -> (u32, u32) {
        use image::GenericImageView;
        let (width, height) = self.image.dimensions();
        if matches!(
            self.orientation,
            Orientation::Rotate90
                | Orientation::Rotate270
                | Orientation::Rotate90FlipH
                | Orientation::Rotate270FlipH
        ) {
            (height, width)
        } else {
            (width, height)
        }
    }
}

fn decode_image(input: impl BufRead + Seek, path: &Path) -> Result<Option<DecodedImage>> {
    let mut reader = ImageReader::new(input).with_guessed_format()?;
    let format = match reader.format() {
        Some(format @ (ImageFormat::Png | ImageFormat::Jpeg | ImageFormat::WebP)) => format,
        _ => {
            let image_extension = path
                .extension()
                .and_then(|extension| extension.to_str())
                .is_some_and(|extension| {
                    ["png", "jpg", "jpeg", "webp"]
                        .iter()
                        .any(|supported| extension.eq_ignore_ascii_case(supported))
                });
            if image_extension {
                return Err(
                    "The file does not contain a recognizable JPEG, PNG, or WebP image.".into(),
                );
            }
            return Ok(None);
        }
    };
    let mut limits = image_limits();
    reader.limits(limits.clone());
    let mut decoder = reader.into_decoder()?;
    limits.reserve(decoder.total_bytes())?;
    let orientation = decoder.orientation()?;
    let image = DynamicImage::from_decoder(decoder)?;
    Ok(Some(DecodedImage {
        image,
        format,
        orientation,
    }))
}

fn portable_relative(path: &Path) -> Result<String> {
    let mut parts = Vec::new();
    for component in path.components() {
        let Component::Normal(part) = component else {
            return Err("The source path is not relative to the import folder.".into());
        };
        parts.push(part.to_str().ok_or("The source name is not valid UTF-8.")?);
    }
    if parts.is_empty() {
        return Err("The source path has no file name.".into());
    }
    Ok(parts.join("/"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::{codecs::jpeg::JpegEncoder, ImageEncoder, RgbImage};
    use sha2::{Digest, Sha256};

    #[test]
    fn scans_by_content_and_records_orientation_hashes_and_per_file_errors() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path();
        let folder = root.join("nested");
        fs::create_dir(&folder)?;
        let pixels = RgbImage::new(3, 2);
        pixels.save(root.join("ordinary.png"))?;
        let mut jpeg = Vec::new();
        let mut encoder = JpegEncoder::new(&mut jpeg);
        // A little-endian TIFF directory containing EXIF Orientation=6 (90° clockwise).
        encoder.set_exif_metadata(vec![
            b'I', b'I', 42, 0, 8, 0, 0, 0, 1, 0, 0x12, 0x01, 3, 0, 1, 0, 0, 0, 6, 0, 0, 0, 0, 0, 0,
            0,
        ])?;
        encoder.write_image(pixels.as_raw(), 3, 2, image::ExtendedColorType::Rgb8)?;
        fs::write(folder.join("rotated.dat"), &jpeg)?;
        fs::write(root.join("corrupt.PNG"), b"\x89PNG\r\n\x1a\ntruncated")?;
        fs::write(root.join("notes.txt"), b"notes")?;
        fs::write(root.join("fake.jpg"), b"not an image")?;

        let entries = scan_media_folder(root)?.entries;
        let expected_path = Path::new("nested").join("rotated.dat");
        assert_eq!(
            entries
                .iter()
                .map(|entry| entry.relative_path.as_str())
                .collect::<Vec<_>>(),
            [
                "corrupt.PNG",
                "fake.jpg",
                expected_path.to_str().unwrap(),
                "notes.txt",
                "ordinary.png"
            ]
        );
        assert!(matches!(entries[0].outcome, MediaScanOutcome::Error { .. }));
        assert!(matches!(entries[1].outcome, MediaScanOutcome::Error { .. }));
        assert!(matches!(&entries[2].outcome, MediaScanOutcome::Ready {
            width: 2, height: 3, exif_orientation: 6, mime_type: "image/jpeg", sha256, byte_count,
        } if *byte_count == jpeg.len() as u64 && *sha256 == format!("{:x}", Sha256::digest(&jpeg))));
        assert!(matches!(
            entries[3].outcome,
            MediaScanOutcome::Skipped { .. }
        ));
        assert!(matches!(
            &entries[4].outcome,
            MediaScanOutcome::Ready {
                width: 3,
                height: 2,
                exif_orientation: 1,
                mime_type: "image/png",
                ..
            }
        ));
        assert_eq!(fs::read(folder.join("rotated.dat"))?, jpeg);
        Ok(())
    }

    #[cfg(unix)]
    #[test]
    fn skips_symbolic_links_and_reports_unrepresentable_paths() -> Result<()> {
        use std::os::unix::{ffi::OsStrExt, fs::symlink};
        let fixture = tempfile::tempdir()?;
        let root = fixture.path();
        symlink(root, root.join("loop"))?;
        symlink("/no-such-path", root.join("broken.png"))?;
        fs::write(
            root.join(std::ffi::OsStr::from_bytes(b"invalid\xff.png")),
            b"test",
        )?;
        let entries = scan_media_folder(root)?.entries;
        assert_eq!(entries.len(), 3);
        assert!(matches!(
            entries[0].outcome,
            MediaScanOutcome::Skipped {
                reason: "Symbolic links are skipped."
            }
        ));
        assert!(matches!(entries[1].outcome, MediaScanOutcome::Error { .. }));
        assert!(matches!(
            entries[2].outcome,
            MediaScanOutcome::Skipped {
                reason: "Symbolic links are skipped."
            }
        ));
        assert!(scan_media_folder(&root.join("does-not-exist")).is_err());
        Ok(())
    }
}
