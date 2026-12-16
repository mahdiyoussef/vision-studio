import { apiJson as req } from '@/services/apiClient';

export interface SemanticSearchResult {
  query: string;
  total_results: number;
  results: { id: string; filename: string; similarity_score: number }[];
}

export const searchSemanticImages = (projectId: string, query: string, topK = 6) =>
  req<SemanticSearchResult>(`/projects/${projectId}/search`, {
    method: 'POST',
    body: JSON.stringify({ query, top_k: topK }),
  });

export interface ClusterListResult {
  project_id: string;
  clusters: { cluster_id: number; size: number; member_ids: string[] }[];
}

export const listImageClusters = (projectId: string, numClusters = 3) =>
  req<ClusterListResult>(`/projects/${projectId}/clusters?num_clusters=${numClusters}`);
