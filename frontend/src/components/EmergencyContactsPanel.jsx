import React, { useCallback, useEffect, useState } from 'react';
import { Phone, Plus, Trash2 } from 'lucide-react';
import { apiFetch } from '../lib/api';

export default function EmergencyContactsPanel({ patientId }) {
  const [contacts, setContacts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [contactName, setContactName] = useState('');
  const [relationship, setRelationship] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');

  const loadContacts = useCallback(async () => {
    if (!patientId) return;
    setLoading(true);
    setError('');
    try {
      const data = await apiFetch(`/api/patients/${patientId}/emergency-contacts`);
      setContacts(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err?.message || 'Could not load emergency contacts.');
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    loadContacts();
  }, [loadContacts]);

  const handleAdd = async (e) => {
    e.preventDefault();
    if (!contactName.trim() || !phone.trim()) return;
    setError('');
    try {
      await apiFetch(`/api/patients/${patientId}/emergency-contacts`, {
        method: 'POST',
        body: {
          contact_name: contactName.trim(),
          relationship_to_patient: relationship.trim() || null,
          phone: phone.trim(),
          email: email.trim() || null,
          priority: contacts.length + 1,
        },
      });
      setContactName('');
      setRelationship('');
      setPhone('');
      setEmail('');
      setShowForm(false);
      await loadContacts();
    } catch (err) {
      setError(err?.message || 'Could not add contact.');
    }
  };

  const handleDelete = async (contactId) => {
    try {
      await apiFetch(`/api/patients/${patientId}/emergency-contacts/${contactId}`, { method: 'DELETE' });
      await loadContacts();
    } catch (err) {
      setError(err?.message || 'Could not delete contact.');
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Phone className="w-5 h-5 text-teal-600" aria-hidden="true" />
          <h3 className="text-base font-semibold text-slate-900">Emergency Contacts</h3>
        </div>
        <button
          type="button"
          onClick={() => setShowForm((p) => !p)}
          className="inline-flex items-center gap-1.5 px-3 py-2 min-h-[44px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700"
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
          {showForm ? 'Cancel' : 'Add Contact'}
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-sm text-rose-700">
          {error}
        </div>
      )}

      {showForm && (
        <form onSubmit={handleAdd} className="bg-slate-50 rounded-xl border border-slate-200 p-3.5 grid grid-cols-1 sm:grid-cols-2 gap-3">
          <input
            type="text"
            required
            placeholder="Contact name"
            aria-label="Contact name"
            value={contactName}
            onChange={(e) => setContactName(e.target.value)}
            className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
          <input
            type="text"
            placeholder="Relationship (e.g., Daughter, Doctor)"
            aria-label="Relationship"
            value={relationship}
            onChange={(e) => setRelationship(e.target.value)}
            className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
          <input
            type="tel"
            required
            placeholder="Phone number"
            aria-label="Phone number"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
          <input
            type="email"
            placeholder="Email (optional)"
            aria-label="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
          <div className="sm:col-span-2">
            <button type="submit" className="px-4 py-2 min-h-[44px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700">
              Save Contact
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <p className="text-sm text-slate-500">Loading contacts...</p>
      ) : contacts.length === 0 ? (
        <p className="text-sm text-slate-500">No emergency contacts added yet.</p>
      ) : (
        <ul className="space-y-2">
          {contacts.map((c) => (
            <li key={c.id} className="rounded-xl border border-slate-200 px-3 py-2.5 flex items-center justify-between gap-2 text-sm">
              <div>
                <p className="font-medium text-slate-800">
                  {c.contact_name}
                  {c.relationship_to_patient ? ` (${c.relationship_to_patient})` : ''}
                </p>
                <p className="text-xs text-slate-500">
                  {c.phone}{c.email ? ` · ${c.email}` : ''}
                </p>
              </div>
              <button
                type="button"
                onClick={() => handleDelete(c.id)}
                aria-label={`Delete ${c.contact_name}`}
                className="p-2 rounded-lg border border-slate-200 text-rose-600 hover:bg-rose-50"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
