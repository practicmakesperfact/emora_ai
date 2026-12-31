// ============================================================
// Emora AI — RAG API
// GET /rag/search - Search the knowledge base
// GET /rag/status - Get RAG service status (Admin only)
// ============================================================

import apiClient from './client';
import type { RAGSearchResponse, RAGStatusResponse } from '@/types';

export const ragApi = {
  /** GET /rag/search — Search the knowledge base */
  search: async (query: string, topK = 5): Promise<RAGSearchResponse> => {
    const res = await apiClient.get<RAGSearchResponse>('/rag/search', {
      params: { q: query, n_results: topK },
    });
    return res.data;
  },

  /** GET /rag/status — Get RAG service status (Admin only) */
  getStatus: async (): Promise<RAGStatusResponse> => {
    const res = await apiClient.get<RAGStatusResponse>('/rag/status');
    return res.data;
  },
};
