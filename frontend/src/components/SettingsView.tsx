import React, { useEffect, useState } from 'react';
import { CheckCircle2, Shield, UserCheck } from 'lucide-react';
import { apiRequest } from '../api';
import { useSaving } from '../hooks';
import { User, UserRole } from '../types';
import { ErrorMessage } from './ErrorMessage';

interface WorkspaceUser {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  department: string;
  is_active: number;
}

interface SettingsViewProps {
  user: User;
  onUserUpdated: (user: User) => void;
}

export const SettingsView: React.FC<SettingsViewProps> = ({ user, onUserUpdated }) => {
  const [fullName, setFullName] = useState(user.full_name);
  const [department, setDepartment] = useState(user.department);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [usersList, setUsersList] = useState<WorkspaceUser[]>([]);
  const [usersError, setUsersError] = useState<string | null>(null);
  const { saving, runSave } = useSaving();

  useEffect(() => {
    if (user.role === 'administrator') {
      apiRequest<{ items: WorkspaceUser[] }>('/api/users')
        .then((res) => setUsersList(res.items))
        .catch((err) => setUsersError(err instanceof Error ? err.message : 'Failed to load users'));
    }
  }, [user.role]);

  const updateAccess = (id: number, change: { role?: UserRole; is_active?: boolean }) =>
    runSave(async () => {
      setUsersError(null);
      try {
        const res = await apiRequest<{ user: WorkspaceUser }>(`/api/users/${id}`, {
          method: 'PATCH',
          body: JSON.stringify(change),
        });
        setUsersList((list) => list.map((u) => (u.id === id ? res.user : u)));
      } catch (err) {
        setUsersError(err instanceof Error ? err.message : 'Failed to update access');
      }
    });

  const handleSaveProfile = (e: React.FormEvent) => {
    e.preventDefault();
    return runSave(async () => {
      setSavedMsg(null);
      setError(null);
      try {
        const res = await apiRequest<{ user: User }>('/api/auth/profile', {
          method: 'PATCH',
          body: JSON.stringify({ full_name: fullName, department }),
        });
        onUserUpdated(res.user);
        setSavedMsg('Profile updated.');
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to save profile');
      }
    });
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h2 className="text-xl font-bold text-white">Workspace & Profile Settings</h2>
        <p className="text-xs text-slate-400">Manage your OPERIX profile and role-based workspace permissions.</p>
      </div>

      <div className="glass-panel rounded-2xl p-6">
        <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
          <UserCheck className="h-4 w-4 text-cyan-400" /> My Profile
        </h3>
        {savedMsg && (
          <div className="mb-4 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200 flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" /> {savedMsg}
          </div>
        )}
        <form onSubmit={handleSaveProfile} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="text-xs text-slate-400">Full Name</label>
              <input
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="mt-1 w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="text-xs text-slate-400">Department</label>
              <input
                value={department}
                onChange={(e) => setDepartment(e.target.value)}
                className="mt-1 w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
              />
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 text-xs text-slate-400">
            <div>Email: <span className="text-slate-200">{user.email}</span></div>
            <div>Assigned Role: <span className="capitalize text-cyan-300 font-semibold">{user.role}</span></div>
          </div>
          <ErrorMessage message={error} />
          <button
            type="submit"
            disabled={saving}
            className="rounded-xl bg-gradient-to-r from-[#2563EB] to-[#7C3AED] px-4 py-2 text-xs font-semibold text-white cursor-pointer disabled:opacity-50"
          >
            Save Profile
          </button>
        </form>
      </div>

      {user.role === 'administrator' && (
        <div className="glass-panel rounded-2xl p-6">
          <h3 className="text-sm font-semibold text-white flex items-center gap-2">
            <Shield className="h-4 w-4 text-purple-400" /> Administrator: Workspace Users & Roles
          </h3>
          <p className="mt-1 mb-4 text-xs text-slate-400">
            New sign-ups appear here without access. Set the role, then allow access.
          </p>
          <ErrorMessage message={usersError} />
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-4">Name</th>
                  <th className="py-2 pr-4">Email</th>
                  <th className="py-2 pr-4">Department</th>
                  <th className="py-2 pr-4">Role</th>
                  <th className="py-2">Access</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {usersList.map((u) => (
                  <tr key={u.id}>
                    <td className="py-2.5 pr-4 text-white font-medium">{u.full_name}</td>
                    <td className="py-2.5 pr-4 text-slate-300">{u.email}</td>
                    <td className="py-2.5 pr-4 text-slate-400">{u.department}</td>
                    {u.id === user.id ? (
                      <>
                        <td className="py-2.5 pr-4 capitalize text-cyan-300 font-semibold">{u.role}</td>
                        <td className="py-2.5 text-slate-400">You</td>
                      </>
                    ) : (
                      <>
                        <td className="py-2.5 pr-4">
                          <select
                            aria-label={`Role for ${u.full_name}`}
                            value={u.role}
                            disabled={saving}
                            onChange={(e) => updateAccess(u.id, { role: e.target.value as UserRole })}
                            className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-1.5 text-xs text-white cursor-pointer disabled:opacity-50"
                          >
                            <option value="administrator">Administrator</option>
                            <option value="manager">Manager</option>
                            <option value="staff">Staff</option>
                          </select>
                        </td>
                        <td className="py-2.5">
                          <button
                            type="button"
                            disabled={saving}
                            onClick={() => updateAccess(u.id, { is_active: !u.is_active })}
                            className={`whitespace-nowrap rounded-xl px-3 py-1.5 text-xs cursor-pointer disabled:opacity-50 ${
                              u.is_active
                                ? 'border border-slate-700 text-slate-300'
                                : 'bg-gradient-to-r from-[#2563EB] to-[#7C3AED] font-semibold text-white'
                            }`}
                          >
                            {u.is_active ? 'Remove access' : 'Allow access'}
                          </button>
                        </td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
