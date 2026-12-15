import { useEffect, useState } from 'react';
import {
  adjudicateReviewSubmission, createReviewAssignment, fetchMediaReviewHistory, fetchReviewQueue,
  fetchReviewSubmissions, submitMediaReview,
  type ReviewSubmission,
  type ReviewDecision, type ReviewQueueItem, type ReviewStatus,
} from '@/services/studioApi';
import { Button } from '@/shared/components/ui/button';

const statuses: Record<ReviewStatus, string> = {
  pending: 'Awaiting review', approved: 'Approved', changes_requested: 'Changes requested',
};

interface Props {
  projectId: string;
  mediaId: string;
  revision?: string;
  blocked: boolean;
  canNavigate: boolean;
  onSelectMedia: (id: string) => void;
  onSavingChange?: (saving: boolean) => void;
}

const field = 'block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-400';

export function ReviewQueuePanel({ projectId, mediaId, revision, blocked, canNavigate, onSelectMedia, onSavingChange }: Props) {
  const [items, setItems] = useState<ReviewQueueItem[]>([]);
  const [history, setHistory] = useState<ReviewDecision[]>([]);
  const [historyMedia, setHistoryMedia] = useState('');
  const [filter, setFilter] = useState<ReviewStatus | 'all'>('all');
  const [reviewer, setReviewer] = useState('');
  const [notes, setNotes] = useState('');
  const [result, setResult] = useState('');
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [submissions, setSubmissions] = useState<ReviewSubmission[]>([]);
  const [chosenSubmission, setChosenSubmission] = useState('');
  const [assignmentId, setAssignmentId] = useState('');

  useEffect(() => {
    let cancelled = false;
    setError('');
    setLoading(true);
    void Promise.all([
      fetchReviewQueue(projectId),
      fetchMediaReviewHistory(projectId, mediaId),
      fetchReviewSubmissions(projectId),
    ])
      .then(([queue, decisions, submissions]) => {
        if (cancelled) return;
        setItems(queue);
        setHistory(decisions);
        setSubmissions(submissions.filter((submission) => submission.media_id === mediaId));
        setHistoryMedia(mediaId);
      })
      .catch(() => { if (!cancelled) setError('Could not load the review queue.'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [projectId, mediaId, revision, refresh]);

  useEffect(() => {
    setNotes('');
    setResult('');
  }, [mediaId]);

  const activeItem = items.find((item) => item.media_id === mediaId);
  const visible = items.filter((item) => filter === 'all' || item.review_status === filter);
  const canReview = !blocked && !loading && !saving && !!revision && !!reviewer.trim();

  const submit = async (status: ReviewStatus) => {
    if (!canReview || !revision || (status === 'changes_requested' && !notes.trim())) return;
    setSaving(true);
    onSavingChange?.(true);
    setError('');
    setResult('');
    try {
      await submitMediaReview(projectId, mediaId, status, notes.trim(), reviewer.trim(), revision);
      setNotes('');
      setResult(`${statuses[status]}. Decision saved.`);
      setRefresh((count) => count + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not record the review.');
    } finally {
      setSaving(false);
      onSavingChange?.(false);
    }
  };

  const assign = async () => {
    if (!reviewer.trim() || saving || blocked) return;
    setSaving(true);
    onSavingChange?.(true);
    setError('');
    try {
      const assignment = await createReviewAssignment(projectId, mediaId, reviewer.trim()) as { id: string };
      setAssignmentId(assignment.id);
      setResult('Independent reviewer assignment saved.');
      setRefresh((count) => count + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create the assignment.');
    } finally {
      setSaving(false);
      onSavingChange?.(false);
    }
  };

  const adjudicate = async () => {
    if (!revision || !reviewer.trim() || !chosenSubmission || saving || blocked) return;
    setSaving(true);
    onSavingChange?.(true);
    setError('');
    try {
      await adjudicateReviewSubmission(
        projectId,
        mediaId,
        reviewer.trim(),
        chosenSubmission,
        revision,
        notes.trim() || undefined,
      );
      setResult('Adjudicated submission saved as the resolved revision.');
      setRefresh((count) => count + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not adjudicate the submission.');
    } finally {
      setSaving(false);
      onSavingChange?.(false);
    }
  };

  return (
    <aside aria-label="Annotation review queue" className="w-72 shrink-0 space-y-4 overflow-y-auto border-l border-slate-800 bg-slate-900 p-4 text-xs">
      <h2 className="font-semibold text-slate-100">Review queue</h2>
      <label className="block space-y-1 text-slate-300">
        <span>Review status</span>
        <select className={field} value={filter} onChange={(event) => setFilter(event.target.value as typeof filter)}>
          <option value="all">All images</option>
          {Object.entries(statuses).map(([status, label]) => <option key={status} value={status}>{label}</option>)}
        </select>
      </label>
      <ul className="max-h-44 space-y-1 overflow-y-auto">
        {visible.map((item) => (
          <li key={item.media_id}>
            <button type="button" aria-current={item.media_id === mediaId ? 'true' : undefined}
              disabled={!canNavigate || saving || loading} onClick={() => onSelectMedia(item.media_id)}
              className="flex w-full items-center justify-between gap-2 rounded border border-slate-700 px-2 py-1.5 text-left text-slate-200 hover:bg-slate-800 aria-[current=true]:border-brand-400/70 focus-visible:outline focus-visible:outline-brand-400">
              <span className="truncate">{item.filename}</span>
              <span className="shrink-0 text-slate-400">{statuses[item.review_status]}</span>
            </button>
          </li>
        ))}
      </ul>
      {!loading && !visible.length && <p className="text-slate-400">No images match this status.</p>}
      {error && <div className="space-y-2"><p role="alert" className="text-amber-200">{error}</p>
        <Button size="sm" variant="outline" onClick={() => setRefresh((count) => count + 1)}>Refresh queue</Button>
      </div>}
      <section aria-label="Review decision" className="space-y-2 border-t border-slate-700 pt-3">
        <h3 className="font-medium text-slate-100">{activeItem?.filename ?? 'Current image'}</h3>
        {activeItem?.review_notes && <p className="whitespace-pre-wrap text-slate-300">{activeItem.review_notes}</p>}
        {blocked && !saving && <p className="text-amber-200">Save your annotation changes before recording a decision.</p>}
        <label className="block space-y-1 text-slate-300">
          <span>Reviewer name</span>
          <input className={field} maxLength={100} value={reviewer} disabled={saving} onChange={(event) => setReviewer(event.target.value)} />
        </label>
        <label className="block space-y-1 text-slate-300">
          <span>Review notes</span>
          <textarea className={field} rows={3} maxLength={4000} value={notes} disabled={saving} onChange={(event) => setNotes(event.target.value)} />
        </label>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" disabled={!canReview} onClick={() => void submit('approved')}>Approve image</Button>
          <Button size="sm" variant="outline" disabled={!canReview || !notes.trim()} onClick={() => void submit('changes_requested')}>Request changes</Button>
          <Button size="sm" variant="ghost" disabled={!canReview} onClick={() => void submit('pending')}>Return to queue</Button>
        </div>
        <p role="status" className="text-slate-300">{saving ? 'Recording decision…' : result}</p>
      </section>
      <section aria-label="Independent adjudication" className="space-y-2 border-t border-slate-700 pt-3">
        <h3 className="font-medium text-slate-100">Independent review</h3>
        <Button size="sm" variant="outline" disabled={!canReview || saving} onClick={() => void assign()}>
          Assign this image to reviewer
        </Button>
        {assignmentId && <p className="break-all text-slate-400">Assignment: {assignmentId}</p>}
        <label className="block space-y-1 text-slate-300">
          <span>Choose retained submission</span>
          <select
            className={field}
            value={chosenSubmission}
            disabled={saving}
            onChange={(event) => setChosenSubmission(event.target.value)}
          >
            <option value="">Select submission</option>
            {submissions.map((submission) => (
              <option key={submission.id} value={submission.id}>
                {submission.reviewer_name} · {submission.annotations.length} shapes
              </option>
            ))}
          </select>
        </label>
        <Button
          size="sm"
          disabled={!revision || !reviewer.trim() || !chosenSubmission || saving || blocked}
          onClick={() => void adjudicate()}
        >
          Save adjudication
        </Button>
      </section>
      <section aria-label="Review history" className="space-y-2 border-t border-slate-700 pt-3">
        <h3 className="font-medium text-slate-100">Review history</h3>
        {historyMedia === mediaId && (history.length ? (
          <ol className="space-y-2">
            {history.map((decision) => (
              <li key={decision.id} className="rounded border border-slate-700 px-2 py-1.5 text-slate-300">
                <p>{statuses[decision.status]} · {decision.reviewer_name}</p>
                <time className="text-slate-400" dateTime={decision.created_at}>{new Date(decision.created_at).toLocaleString()}</time>
                {decision.notes && <p className="whitespace-pre-wrap">{decision.notes}</p>}
              </li>
            ))}
          </ol>
        ) : <p className="text-slate-400">No review decisions yet.</p>)}
      </section>
    </aside>
  );
}
