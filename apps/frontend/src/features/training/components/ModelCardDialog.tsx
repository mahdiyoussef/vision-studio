import { useEffect, useState } from 'react';
import { fetchModelCard, rollbackModel, type ModelCard } from '@/services/studioApi';
import { Button } from '@/shared/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/shared/components/ui/dialog';

const stageAction: Record<string, string> = {
  promoted: 'Promoted',
  superseded: 'Replaced in Production',
  rolled_back: 'Restored by rollback',
  stage_changed: 'Stage updated',
};

export function ModelCardDialog({ modelId, onClose, onRollback }: {
  modelId: string;
  onClose: () => void;
  onRollback: () => Promise<void>;
}) {
  const [card, setCard] = useState<ModelCard>();
  const [error, setError] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [restoring, setRestoring] = useState(false);

  useEffect(() => {
    let active = true;
    fetchModelCard(modelId).then((result) => {
      if (active) setCard(result);
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof Error ? reason.message : 'The model card is unavailable.');
    });
    return () => { active = false; };
  }, [modelId]);

  async function restore() {
    setError('');
    setRestoring(true);
    try {
      await rollbackModel(modelId);
      await onRollback();
      onClose();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not restore the previous model.');
    } finally {
      setRestoring(false);
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !restoring) onClose(); }}>
      <DialogContent className="max-w-2xl max-h-[85vh] overflow-y-auto rounded-xl border-slate-800 bg-slate-900 text-slate-100">
        <DialogHeader>
          <DialogTitle>Model card {card && `· v${card.model.version}`}</DialogTitle>
          <DialogDescription className="text-slate-400">
            {card ? `${card.run_name} · ${card.model.stage ?? 'Registered'}` : 'Training provenance and registry history'}
          </DialogDescription>
        </DialogHeader>
        {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
        {!card && !error && <p role="status" className="text-sm text-slate-400">Loading model card…</p>}
        {card && <>
          {card.model.notes && <p className="text-sm text-slate-300">{card.model.notes}</p>}
          <dl className="grid gap-3 rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs">
            <div><dt className="text-slate-400">Frozen dataset SHA-256</dt><dd className="break-all font-mono">{card.dataset_sha256 ?? 'Unavailable'}</dd></div>
            <div><dt className="text-slate-400">Evaluated checkpoint SHA-256</dt><dd className="break-all font-mono">{card.checkpoint_sha256 ?? 'Awaiting evaluation'}</dd></div>
            <div><dt className="text-slate-400">Evaluated ONNX SHA-256</dt><dd className="break-all font-mono">{card.artifact_sha256 ?? 'Awaiting evaluation'}</dd></div>
          </dl>
          {card.evaluation && (
            <p className="text-sm tabular-nums text-slate-300">
              mAP50 {card.evaluation.map50.toFixed(3)} · mAP50–95 {card.evaluation.map50_95.toFixed(3)} · {card.evaluation.validation_images} validation images · {card.evaluation.runtime}
            </p>
          )}
          <section aria-label="Stage history" className="space-y-2">
            <h3 className="text-sm font-semibold">Stage history</h3>
            {card.history.length === 0 && <p className="text-xs text-slate-400">No recorded stage changes.</p>}
            <ul className="divide-y divide-slate-800 text-xs text-slate-300">
              {card.history.map((change, index) => (
                <li key={`${change.created_at}-${index}`} className="py-2">
                  <p>{stageAction[change.action] ?? change.action} · {change.from_stage ?? 'Registered'} → {change.to_stage ?? 'Registered'}</p>
                  <p className="mt-1 break-all text-slate-400">
                    <time dateTime={change.created_at}>{new Date(change.created_at).toLocaleString()}</time>
                    {change.evaluation_id && <> · Evaluation {change.evaluation_id}</>}
                  </p>
                  {change.release_evidence && (
                    <div aria-label="Promotion release evidence" className="mt-2 break-all rounded border border-slate-800 bg-slate-950 p-2 text-slate-400">
                      <p>Release policy passed · artifact SHA-256 {change.release_evidence.artifact_sha256}</p>
                      <ul className="mt-1">
                        {Object.entries(change.release_evidence.checks).map(([name, check]) => (
                          <li key={name}>{name}: {check.measured ?? 'unavailable'} (limit {check.limit})</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </section>
          {card.rollback_model_id && (
            <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3">
              {confirming ? <>
                <p className="w-full text-xs text-slate-300">The previous model will return to Production and this version will be archived.</p>
                <Button size="sm" variant="outline" disabled={restoring} onClick={() => setConfirming(false)}>Cancel rollback</Button>
                <Button size="sm" autoFocus disabled={restoring} onClick={restore}>Confirm rollback</Button>
              </> : <Button size="sm" variant="outline" onClick={() => setConfirming(true)}>Restore previous Production model</Button>}
              {restoring && <p role="status" className="text-xs text-slate-400">Restoring previous model…</p>}
            </div>
          )}
        </>}
      </DialogContent>
    </Dialog>
  );
}
