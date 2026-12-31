// ============================================================
// Emora AI — Admin User Management Page
// View all users, search, and delete accounts
// ============================================================

'use client';

import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Search, User, Trash2, Mail, Calendar, Shield } from 'lucide-react';
import { usersApi } from '@/lib/api/users.api';
import { Card } from '@/components/common/Card';
import { Button } from '@/components/common/Button';
import { Input } from '@/components/common/Input';
import { Badge } from '@/components/common/Badge';
import { Modal } from '@/components/common/Modal';
import { LoadingPage, ErrorMessage, EmptyState, InlineError } from '@/components/common/Feedback';
import { formatDateTime } from '@/utils';
import type { User as UserType } from '@/types';

export default function AdminUsersPage() {
  const [searchQuery, setSearchQuery] = useState('');
  const [deleteUser, setDeleteUser] = useState<UserType | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const queryClient = useQueryClient();

  const { data: users, isLoading, error, refetch } = useQuery({
    queryKey: ['users-list'],
    queryFn: () => usersApi.listUsers(0, 500),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => usersApi.deleteUser(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users-list'] });
      setDeleteUser(null);
      setErrorMessage(null);
    },
    onError: (err: any) => {
      setErrorMessage(err.response?.data?.detail || 'Failed to delete user');
    },
  });

  if (isLoading) return <LoadingPage />;
  if (error) return <ErrorMessage message="Failed to load users" onRetry={() => refetch()} />;

  // Filter users based on search query
  const filteredUsers = users?.filter((user) => {
    const query = searchQuery.toLowerCase();
    return (
      user.full_name.toLowerCase().includes(query) ||
      user.email.toLowerCase().includes(query) ||
      user.id.toString().includes(query) ||
      user.role?.name.toLowerCase().includes(query)
    );
  }) || [];

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">User Management</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            View and manage all registered users ({users?.length || 0} total)
          </p>
        </div>
      </div>

      {/* Search Bar */}
      <Card>
        <Input
          placeholder="Search by name, email, ID, or role..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          leftIcon={<Search className="w-4 h-4" />}
        />
      </Card>

      {/* Error notification */}
      {errorMessage && <InlineError message={errorMessage} />}

      {/* Users List */}
      {filteredUsers.length === 0 ? (
        <EmptyState
          title="No users found"
          description={searchQuery ? "No users match your search query" : "No users registered yet"}
          icon={<User className="w-12 h-12 text-slate-300" />}
        />
      ) : (
        <div className="grid grid-cols-1 gap-3">
          {filteredUsers.map((user) => (
            <Card key={user.id} hover className="p-4">
              <div className="flex items-start justify-between gap-4">
                {/* User Info */}
                <div className="flex items-start gap-3 flex-1">
                  {/* Avatar */}
                  <div className="w-12 h-12 rounded-full bg-indigo-50 text-indigo-600 flex items-center justify-center font-bold text-lg shrink-0">
                    {user.full_name.charAt(0).toUpperCase()}
                  </div>

                  {/* Details */}
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1">
                      <h3 className="font-semibold text-slate-800 text-base">
                        {user.full_name}
                      </h3>
                      <Badge 
                        variant={
                          user.role?.name === 'Admin' ? 'info' : 
                          user.role?.name === 'Counselor' ? 'warning' : 
                          'default'
                        }
                        className="text-xs"
                      >
                        {user.role?.name.toUpperCase() || 'USER'}
                      </Badge>
                    </div>

                    <div className="space-y-1 text-xs text-slate-500">
                      <div className="flex items-center gap-1.5">
                        <Mail className="w-3 h-3" aria-hidden />
                        <span>{user.email}</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Calendar className="w-3 h-3" aria-hidden />
                        <span>Joined {formatDateTime(user.created_at)}</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Shield className="w-3 h-3" aria-hidden />
                        <span>User ID: #{user.id}</span>
                      </div>
                    </div>

                    {/* Optional fields */}
                    {(user.mental_wellness_goal || user.emergency_contact) && (
                      <div className="mt-2 pt-2 border-t border-slate-100 text-xs text-slate-600">
                        {user.mental_wellness_goal && (
                          <p className="mb-1">
                            <span className="font-medium">Goal:</span> {user.mental_wellness_goal}
                          </p>
                        )}
                        {user.emergency_contact && (
                          <p>
                            <span className="font-medium">Emergency:</span> {user.emergency_contact}
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                {/* Actions */}
                <div className="flex items-center gap-2">
                  <Button
                    variant="danger"
                    size="sm"
                    leftIcon={<Trash2 className="w-3.5 h-3.5" />}
                    onClick={() => setDeleteUser(user)}
                  >
                    Delete
                  </Button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* Delete Confirmation Modal */}
      <Modal
        isOpen={!!deleteUser}
        onClose={() => setDeleteUser(null)}
        title="Delete user account?"
        size="sm"
      >
        {deleteUser && (
          <>
            <p className="text-sm text-slate-600 mb-3 leading-relaxed">
              Are you sure you want to permanently delete <strong>{deleteUser.full_name}</strong> (#{deleteUser.id})?
            </p>
            <p className="text-sm text-slate-600 mb-5 leading-relaxed">
              All associated data (conversations, mood logs, journal entries) will be permanently removed. This action cannot be undone.
            </p>
            <div className="flex gap-3 justify-end">
              <Button variant="ghost" onClick={() => setDeleteUser(null)}>
                Cancel
              </Button>
              <Button
                variant="danger"
                isLoading={deleteMutation.isPending}
                onClick={() => deleteUser && deleteMutation.mutate(deleteUser.id)}
              >
                Delete User
              </Button>
            </div>
          </>
        )}
      </Modal>
    </div>
  );
}
