import React, { useState } from 'react';
import { Search, X, Sparkles, PieChart, CheckCircle2, Image as ImageIcon } from 'lucide-react';
import { searchSemanticImages, listImageClusters, SemanticSearchResult, ClusterListResult } from '../../api/studioApi';
import { getMediaThumbnailUrl } from '../../api/mediaApi';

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
  const [searchResult, setSearchResult] = useState<SemanticSearchResult | null>(null);
  const [clusters, setClusters] = useState<ClusterListResult | null>(null);
  const [activeTab, setActiveTab] = useState<'search' | 'clusters'>('search');

  if (!isOpen) return null;

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    try {
      const data = await searchSemanticImages(projectId, query);
      setSearchResult(data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleLoadClusters = async () => {
    setActiveTab('clusters');
    setLoading(true);
    try {
      const data = await listImageClusters(projectId, 4);
      setClusters(data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className="bg-slate-900 border border-slate-700 rounded-xl max-w-3xl w-full p-6 shadow-2xl flex flex-col max-h-[85vh]">
        {/* Header */}
        <div className="flex items-center justify-between pb-4 border-b border-slate-800">
          <div className="flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-indigo-400" />
            <h2 className="text-lg font-semibold text-white">Local Semantic Search & Auto-Clustering</h2>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-white"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Tab switcher */}
        <div className="flex items-center gap-2 pt-4">
          <button
            onClick={() => setActiveTab('search')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1.5 transition-colors ${
              activeTab === 'search' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:bg-slate-800'
            }`}
          >
            <Search className="w-3.5 h-3.5" /> Semantic Search
          </button>
          <button
            onClick={handleLoadClusters}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1.5 transition-colors ${
              activeTab === 'clusters' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:bg-slate-800'
            }`}
          >
            <PieChart className="w-3.5 h-3.5" /> Auto-Clusters (UMAP / K-Means)
          </button>
        </div>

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
                    placeholder="Search by visual concept: e.g. 'crowded intersection', 'rainy', 'vehicle'..."
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg pl-9 pr-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                  />
                </div>
                <button
                  type="submit"
                  disabled={loading}
                  className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium transition-colors"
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
                      <div
                        key={res.id}
                        onClick={() => {
                          if (onSelectMedia) onSelectMedia(res.id);
                        }}
                        className="p-2 rounded-lg border border-slate-800 bg-slate-950/60 hover:border-indigo-500/50 cursor-pointer transition-all flex flex-col gap-2"
                      >
                        <div className="h-28 rounded bg-slate-800 flex items-center justify-center overflow-hidden">
                          <img
                            src={getMediaThumbnailUrl(res.id)}
                            alt={res.filename}
                            className="w-full h-full object-cover"
                            onError={(e) => {
                              (e.target as HTMLImageElement).style.display = 'none';
                            }}
                          />
                        </div>
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-slate-300 truncate font-mono text-[11px]">{res.filename}</span>
                          <span className="text-indigo-400 font-semibold text-[10px]">
                            {Math.round(res.similarity_score * 100)}% match
                          </span>
                        </div>
                      </div>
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
                        <span className="text-xs font-bold text-white">Cluster #{c.cluster_id + 1}</span>
                        <span className="px-2 py-0.5 rounded text-[10px] bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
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
      </div>
    </div>
  );
};
