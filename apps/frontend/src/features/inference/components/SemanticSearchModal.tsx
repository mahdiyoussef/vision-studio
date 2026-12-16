import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/shared/components/ui/dialog';
import React, { useState } from 'react';
import { Search, PieChart, CheckCircle2, Image as ImageIcon } from 'lucide-react';
import { searchSemanticImages, listImageClusters, SemanticSearchResult, ClusterListResult } from '@/services/studioApi';
import { getMediaThumbnailUrl } from '@/features/media/api/mediaApi';

interface SemanticSearchModalProps {
  projectId: string;
  isOpen: boolean;
  onClose: () => void;
  onSelectMedia?: (mediaId: string) => void;
}

export const SemanticSearchModal: React.FC<SemanticSearchModalProps> = ({
  projectId,
  isOpen,
  onClose,
  onSelectMedia,
}) => {
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [searchResult, setSearchResult] = useState<SemanticSearchResult | null>(null);
  const [clusters, setClusters] = useState<ClusterListResult | null>(null);
  const [activeTab, setActiveTab] = useState<'search' | 'clusters'>('search');

  if (!isOpen) return null;

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setError('');
    setLoading(true);
    try {
      const data = await searchSemanticImages(projectId, query);
      setSearchResult(data);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not search these images.');
    } finally {
      setLoading(false);
    }
  };

  const handleLoadClusters = async () => {
    setActiveTab('clusters');
    setError('');
    setLoading(true);
    try {
      const data = await listImageClusters(projectId, 4);
      setClusters(data);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load image clusters.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={isOpen} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="flex max-w-3xl flex-col">
        <DialogHeader>
          <DialogTitle>Local Semantic Search & Auto-Clustering</DialogTitle>
          <DialogDescription>Find related images or inspect visual clusters in this project.</DialogDescription>
        </DialogHeader>

        {/* Tab switcher */}
        <div className="flex items-center gap-2 pt-4">
          <button
            aria-pressed={activeTab === 'search'}
            onClick={() => { setActiveTab('search'); setError(''); }}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1.5 transition-colors ${
              activeTab === 'search' ? 'bg-brand-600 text-primary-foreground' : 'text-slate-400 hover:bg-slate-800'
            }`}
          >
            <Search className="w-3.5 h-3.5" /> Semantic Search
          </button>
          <button
            onClick={handleLoadClusters}
            aria-pressed={activeTab === 'clusters'}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1.5 transition-colors ${
              activeTab === 'clusters' ? 'bg-brand-600 text-primary-foreground' : 'text-slate-400 hover:bg-slate-800'
            }`}
          >
            <PieChart className="w-3.5 h-3.5" /> Auto-Clusters (UMAP / K-Means)
          </button>
        </div>

        {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}

        {/* Tab Content */}
        <div className="flex-1 overflow-y-auto py-4">
          {activeTab === 'search' && (
            <div className="space-y-4">
              <form onSubmit={handleSearch} className="flex gap-2">
                <div className="relative flex-1">
                  <Search className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    aria-label="Visual search"
                    placeholder="Search by visual concept"
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg pl-9 pr-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  />
                </div>
                <button
                  type="submit"
                  disabled={loading}
                  className="px-4 py-2 rounded-lg bg-brand-600 hover:bg-brand-500 text-primary-foreground text-xs font-medium transition-colors"
                >
                  {loading ? 'Searching...' : 'Search'}
                </button>
              </form>

              {searchResult && (
                <div className="space-y-3">
                  <div className="text-xs text-slate-400">
                    Found {searchResult.total_results} matching images for query: &quot;{searchResult.query}&quot;
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                    {searchResult.results.map((res) => (
                      <button
                        type="button"
                        key={res.id}
                        onClick={() => onSelectMedia?.(res.id)}
                        disabled={!onSelectMedia}
                        className="min-w-0 p-2 rounded-lg border border-slate-800 bg-slate-950/60 hover:border-brand-500/50 transition-colors flex flex-col gap-2 text-left"
                      >
                        <span className="h-28 w-full rounded bg-slate-800 flex items-center justify-center overflow-hidden">
                          <img
                            src={getMediaThumbnailUrl(res.id)}
                            alt=""
                            className="w-full h-full object-cover"
                            onError={(e) => {
                              (e.target as HTMLImageElement).style.display = 'none';
                            }}
                          />
                        </span>
                        <span className="flex w-full items-center justify-between gap-2 text-xs">
                          <span className="text-slate-300 truncate font-mono text-[11px]">{res.filename}</span>
                          <span className="shrink-0 text-brand-400 font-medium text-[11px]">
                            {Math.round(res.similarity_score * 100)}% match
                          </span>
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {!searchResult && (
                <div className="text-center py-12 text-slate-500">
                  <ImageIcon className="w-12 h-12 mx-auto mb-2 opacity-40" />
                  <p className="text-xs">Enter a search prompt to find visually similar images offline.</p>
                </div>
              )}
            </div>
          )}

          {activeTab === 'clusters' && (
            <div className="space-y-4">
              {clusters ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {clusters.clusters.map((c) => (
                    <div
                      key={c.cluster_id}
                      className="p-4 rounded-xl border border-slate-800 bg-slate-950/60 flex flex-col justify-between"
                    >
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-xs font-semibold text-white">Cluster #{c.cluster_id + 1}</span>
                        <span className="px-2 py-0.5 rounded text-[11px] bg-brand-500/10 text-brand-400 border border-brand-500/20">
                          {c.size} assets
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400">
                        {c.member_ids.length > 0 ? (
                          <div className="flex items-center gap-1 text-emerald-400">
                            <CheckCircle2 className="w-3.5 h-3.5" /> Dense feature cluster
                          </div>
                        ) : (
                          'No samples in cluster'
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-12 text-slate-500">
                  <p className="text-xs">Analyzing spatial cluster distributions...</p>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="pt-4 border-t border-slate-800 flex justify-end">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-medium transition-colors"
          >
            Close
          </button>
        </div>
      </DialogContent>
    </Dialog>
  );
};
