// ============================================================
// Emora AI — Admin Dashboard Page
// Overview of system stats, incidents, and document listings
// ============================================================

'use client';

import React from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { Shield, FileText, AlertTriangle, ArrowRight, CheckCircle, AlertCircle, Database } from 'lucide-react';
import { crisisApi } from '@/lib/api/crisis.api';
import { documentsApi } from '@/lib/api/documents.api';
import { ragApi } from '@/lib/api/rag.api';
import { Card } from '@/components/common/Card';
import { Button } from '@/components/common/Button';
import { LoadingPage, ErrorMessage } from '@/components/common/Feedback';
import { ROUTES } from '@/constants';

export default function AdminDashboardPage() {
  const { data: incidents, isLoading: incLoading } = useQuery({
    queryKey: ['incidents'],
    queryFn: () => crisisApi.listIncidents(0, 100),
  });

  const { data: docs, isLoading: docsLoading } = useQuery({
    queryKey: ['documents'],
    queryFn: () => documentsApi.listDocuments(0, 100),
  });

  const { data: ragStatus, isLoading: ragLoading } = useQuery({
    queryKey: ['rag-status'],
    queryFn: () => ragApi.getStatus(),
  });

  if (incLoading || docsLoading || ragLoading) return <LoadingPage />;

  const activeIncidents = incidents?.filter((i) => !i.resolved) || [];
  const resolvedIncidents = incidents?.filter((i) => i.resolved) || [];

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Dashboard</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          System overview, incident monitoring, and knowledge base management.
        </p>
      </div>

      {/* Incident Stats - Clickable Cards */}
      <section aria-labelledby="incidents-heading">
        <h2 id="incidents-heading" className="text-sm font-semibold text-slate-700 uppercase tracking-wider mb-3">
          Crisis Incidents Overview
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {/* Active Incidents Card */}
          <Link href={ROUTES.COUNSELOR_INCIDENTS} className="group">
            <Card hover className="flex items-center gap-4 cursor-pointer transition-all">
              <div className="p-3 rounded-2xl bg-rose-50 text-rose-600 group-hover:bg-rose-100">
                <AlertCircle className="w-6 h-6" aria-hidden />
              </div>
              <div className="flex-1">
                <p className="text-3xl font-bold text-slate-800">{activeIncidents.length}</p>
                <p className="text-sm text-slate-500">Active Incidents</p>
                <p className="text-xs text-slate-400 mt-0.5">Requiring counselor attention</p>
              </div>
              <ArrowRight className="w-5 h-5 text-slate-300 group-hover:text-slate-500 transition-colors" aria-hidden />
            </Card>
          </Link>

          {/* Resolved Incidents Card */}
          <Link href={ROUTES.COUNSELOR_INCIDENTS} className="group">
            <Card hover className="flex items-center gap-4 cursor-pointer transition-all">
              <div className="p-3 rounded-2xl bg-green-50 text-green-600 group-hover:bg-green-100">
                <CheckCircle className="w-6 h-6" aria-hidden />
              </div>
              <div className="flex-1">
                <p className="text-3xl font-bold text-slate-800">{resolvedIncidents.length}</p>
                <p className="text-sm text-slate-500">Resolved Incidents</p>
                <p className="text-xs text-slate-400 mt-0.5">Successfully closed cases</p>
              </div>
              <ArrowRight className="w-5 h-5 text-slate-300 group-hover:text-slate-500 transition-colors" aria-hidden />
            </Card>
          </Link>
        </div>
      </section>

      {/* System Stats Cards */}
      <section aria-labelledby="system-heading">
        <h2 id="system-heading" className="text-sm font-semibold text-slate-700 uppercase tracking-wider mb-3">
          System Resources
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {/* Knowledge Base Card */}
          <Link href={ROUTES.ADMIN_KNOWLEDGE_BASE} className="group">
            <Card hover className="flex items-center gap-4 cursor-pointer">
              <div className="p-3 rounded-2xl bg-indigo-50 text-indigo-600 group-hover:bg-indigo-100">
                <Database className="w-6 h-6" aria-hidden />
              </div>
              <div className="flex-1">
                <p className="text-3xl font-bold text-slate-800">{ragStatus?.total_chunks || 0}</p>
                <p className="text-sm text-slate-500">Knowledge Base Chunks</p>
                <p className="text-xs text-slate-400 mt-0.5">Total in ChromaDB</p>
              </div>
              <ArrowRight className="w-5 h-5 text-slate-300 group-hover:text-slate-500 transition-colors" aria-hidden />
            </Card>
          </Link>

          {/* Documents Card */}
          <Link href={ROUTES.ADMIN_DOCUMENTS} className="group">
            <Card hover className="flex items-center gap-4 cursor-pointer">
              <div className="p-3 rounded-2xl bg-purple-50 text-purple-600 group-hover:bg-purple-100">
                <FileText className="w-6 h-6" aria-hidden />
              </div>
              <div className="flex-1">
                <p className="text-3xl font-bold text-slate-800">{docs?.length || 0}</p>
                <p className="text-sm text-slate-500">Uploaded Documents</p>
                <p className="text-xs text-slate-400 mt-0.5">Custom additions</p>
              </div>
              <ArrowRight className="w-5 h-5 text-slate-300 group-hover:text-slate-500 transition-colors" aria-hidden />
            </Card>
          </Link>
        </div>
      </section>

      {/* Recently Uploaded Documents */}
      <section aria-labelledby="documents-heading">
        <div className="flex items-center justify-between mb-3">
          <h2 id="documents-heading" className="text-sm font-semibold text-slate-700 uppercase tracking-wider">
            Recently Uploaded Documents
          </h2>
          <Link href={ROUTES.ADMIN_DOCUMENTS}>
            <Button variant="ghost" size="sm" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
              View All
            </Button>
          </Link>
        </div>

        {!docs || docs.length === 0 ? (
          <Card className="text-center py-8">
            <FileText className="w-10 h-10 text-slate-300 mx-auto mb-2" aria-hidden />
            <p className="text-slate-500 text-sm font-medium">No custom documents uploaded yet</p>
            <p className="text-slate-400 text-xs mt-1">System is using seeded WHO knowledge base</p>
            <Link href={ROUTES.ADMIN_DOCUMENTS}>
              <Button variant="outline" size="sm" className="mt-3">
                Upload Document
              </Button>
            </Link>
          </Card>
        ) : (
          <div className="space-y-2">
            {docs.slice(0, 5).map((doc) => (
              <Card key={doc.id} className="flex justify-between items-center text-xs hover:bg-slate-50 transition-colors">
                <div className="flex-1">
                  <p className="font-semibold text-slate-800">{doc.title}</p>
                  <p className="text-slate-400 mt-0.5">
                    File: {doc.file_name} · Source: {doc.source || 'General RAG'}
                  </p>
                </div>
                <span className="text-slate-400 text-xs whitespace-nowrap ml-4">
                  {new Date(doc.upload_date).toLocaleDateString()}
                </span>
              </Card>
            ))}
            {docs.length > 5 && (
              <div className="text-center pt-2">
                <Link href={ROUTES.ADMIN_DOCUMENTS}>
                  <Button variant="ghost" size="sm">
                    View {docs.length - 5} more documents
                  </Button>
                </Link>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
