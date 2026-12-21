"use client";
// Model provider: the shared free tier, or the user's own Groq or Gemini key.
// The strong model writes and revises answers; the fast model rewrites searches
// and checks answers. A key is sent once, checked with the provider and stored
// encrypted. Only its last four characters ever come back.
import { SelectHTMLAttributes, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import * as api from "@/lib/api";
import { EASE } from "./Dialog";
import { Button, Input, Spinner } from "./ui";
import { IconCheck, IconChevronDown, IconKey, IconTrash } from "./icons";

type Draft = { provider: api.ProviderId; strong: string; fast: string; key: string };

// The form state for a provider: its saved models if it is the one in use, else its defaults.
function draftFrom(s: api.ProviderSettings, provider: api.ProviderId = s.provider): Draft {
  const spec = s.providers.find((p) => p.id === provider);
  const current = provider === s.provider;
  return {
    provider, key: "",
    strong: (current && s.strong) || spec?.strong || "",
    fast: (current && s.fast) || spec?.fast || "",
  };
}

export function ProviderSettings({ token }: { token: string }) {
  const [settings, setSettings] = useState<api.ProviderSettings | null>(null);
  const [draft, setDraft] = useState<Draft>({ provider: "free", strong: "", fast: "", key: "" });
  const [failed, setFailed] = useState(false);
  const [replacing, setReplacing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // The provider whose key the next click removes. Bound to one provider, so a
  // pending confirmation never carries over when the user switches providers.
  const [confirmRemove, setConfirmRemove] = useState<api.ProviderId | null>(null);
  const removeTimer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    let live = true;
    api.getProvider(token).then((s) => {
      if (!live) return;
      setSettings(s);
      setDraft(draftFrom(s));
    }).catch(() => live && setFailed(true));
    return () => {
      live = false;
      clearTimeout(removeTimer.current);
    };
  }, [token]);

  if (failed) {
    return <p className="text-sm text-(--primary-3)">Couldn&apos;t load your model settings. Reload the page to try again.</p>;
  }
  if (!settings) return <div className="skeleton h-24" />;

  const spec = settings.providers.find((p) => p.id === draft.provider);
  const hint = spec ? settings.keys[spec.id] : undefined;
  const typed = draft.key.trim();
  const dirty = draft.provider !== settings.provider || typed !== ""
    || (!!spec && (draft.strong !== settings.strong || draft.fast !== settings.fast));
  const ready = !spec || (hint && !replacing) || typed.length >= 16;
  const label = (id: string) => spec?.models.find((m) => m.id === id)?.label ?? id;

  function choose(provider: api.ProviderId) {
    setDraft(draftFrom(settings!, provider));
    setReplacing(false);
    setConfirmRemove(null);
    clearTimeout(removeTimer.current);
    setError(null);
    setNotice(null);
  }

  async function save() {
    if (!dirty || !ready || busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const next = await api.saveProvider(token, draft.provider === "free" ? { provider: "free" } : {
        provider: draft.provider, strong: draft.strong, fast: draft.fast, ...(typed ? { key: typed } : {}),
      });
      setSettings(next);
      setDraft(draftFrom(next));
      setReplacing(false);
      setNotice(spec ? `Saved. New answers use your ${spec.label} key.` : "Saved. New answers use the free tier.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save your model settings.");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!spec || busy) return;
    if (confirmRemove !== spec.id) {
      setConfirmRemove(spec.id);
      clearTimeout(removeTimer.current);
      removeTimer.current = setTimeout(() => setConfirmRemove(null), 3500);
      return;
    }
    clearTimeout(removeTimer.current);
    setConfirmRemove(null);
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const next = await api.deleteProviderKey(token, spec.id);
      setSettings(next);
      // Stay on this provider so a new key can go straight in.
      setDraft(draftFrom(next, spec.id));
      setNotice(`${spec.label} key removed.` + (settings!.provider === spec.id ? " New answers use the free tier." : ""));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't remove the key.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <div className="mb-1.5 flex items-center gap-2">
          <label htmlFor="provider" className="text-sm font-medium text-(--primary-2)">Provider</label>
          <AnimatePresence initial={false}>
            {draft.provider === settings.provider && (
              <motion.span key="active" initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.8 }} transition={{ duration: 0.2, ease: EASE }}
                className="rounded-full bg-mark px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-mark-ink">
                In use
              </motion.span>
            )}
          </AnimatePresence>
        </div>
        <Select id="provider" value={draft.provider} disabled={busy}
          onChange={(e) => choose(e.target.value as api.ProviderId)}>
          <option value="free">StudyMate free tier (shared)</option>
          {settings.providers.map((p) => (
            <option key={p.id} value={p.id} disabled={!settings.enabled}>{p.label} · your key</option>
          ))}
        </Select>
        <p className="mt-1.5 text-xs text-(--primary-3)">
          {spec ? spec.description
            : "Everyone shares one Groq quota, so answers can pause when the site is busy. The chat's model menu picks the writing model."}
          {!settings.enabled && " Personal keys aren't turned on for this server yet."}
        </p>
      </div>

      <AnimatePresence initial={false}>
        {spec && (
          <motion.div key={spec.id} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.25, ease: EASE }} className="overflow-hidden">
            <div className="grid gap-4 pb-1 sm:grid-cols-2">
              <ModelField id="strong-model" title="Strong model" role="Writes and revises answers"
                value={draft.strong} models={spec.models} disabled={busy}
                onChange={(strong) => setDraft((d) => ({ ...d, strong }))} />
              <ModelField id="fast-model" title="Fast model" role="Rewrites searches and checks answers"
                value={draft.fast} models={spec.models} disabled={busy}
                onChange={(fast) => setDraft((d) => ({ ...d, fast }))} />
            </div>

            <div className="mt-4">
              {hint && !replacing ? (
                <>
                <p className="text-sm font-medium text-(--primary-2)">API key</p>
                <div className="mt-1.5 flex flex-wrap items-center gap-2 rounded-md border border-(--hairline) px-3.5 py-2">
                  <IconKey size={15} className="text-(--primary-3)" />
                  <span className="font-mono text-sm text-foreground">{hint}</span>
                  <span className="text-xs text-(--primary-3)">saved</span>
                  <span className="ml-auto flex gap-1">
                    <Button variant="ghost" className="px-2.5! py-1!" disabled={busy}
                      onClick={() => { setReplacing(true); setNotice(null); setConfirmRemove(null); }}>Replace</Button>
                    <Button variant="danger" className="px-2.5! py-1!" disabled={busy} onClick={remove}
                      aria-label={confirmRemove === spec.id ? `Confirm removing your ${spec.label} key` : `Remove your ${spec.label} key`}>
                      <IconTrash size={14} /> {confirmRemove === spec.id ? "Confirm remove" : "Remove"}
                    </Button>
                  </span>
                </div>
                </>
              ) : (
                <>
                  <label htmlFor="api-key" className="text-sm font-medium text-(--primary-2)">API key</label>
                  <Input id="api-key" type="password" autoComplete="off" spellCheck={false} maxLength={300}
                    value={draft.key} disabled={busy} className="mt-1.5 font-mono" aria-describedby="api-key-help"
                    placeholder={`Paste your ${spec.label} API key`}
                    onChange={(e) => setDraft((d) => ({ ...d, key: e.target.value }))}
                    onKeyDown={(e) => e.key === "Enter" && save()} />
                  <p id="api-key-help" className="mt-1.5 text-xs text-(--primary-3)">
                    <a href={spec.key_url} target="_blank" rel="noopener noreferrer"
                      className="underline underline-offset-2 hover:text-foreground">Get a {spec.label} key</a>
                    {replacing && (
                      <>
                        {" · "}
                        <button type="button" className="cursor-pointer underline underline-offset-2 hover:text-foreground"
                          onClick={() => { setReplacing(false); setDraft((d) => ({ ...d, key: "" })); }}>
                          Keep the saved key
                        </button>
                      </>
                    )}
                  </p>
                </>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="flex flex-wrap items-center gap-3 border-t border-(--hairline) pt-4">
        <Button onClick={save} disabled={!dirty || !ready || busy}>
          {busy ? <><Spinner /> {typed ? "Checking key" : "Saving"}</> : <><IconCheck size={16} /> Save</>}
        </Button>
        <span aria-live="polite" className="text-sm">
          {error && <span role="alert" className="text-pen">{error}</span>}
          {notice && <span className="text-foreground">{notice}</span>}
          {!error && !notice && spec && !ready && (
            <span className="text-(--primary-3)">Add your {spec.label} key to use it.</span>
          )}
          {!error && !notice && spec && ready && dirty && draft.strong === draft.fast && (
            <span className="text-(--primary-3)">{label(draft.strong)} will do every step.</span>
          )}
        </span>
      </div>
      {spec && (
        <p className="text-xs text-(--primary-3)">
          Your key is checked with the provider, then stored encrypted. Only its last four characters are shown
          again, and it&apos;s used only for your own questions and study tools.
        </p>
      )}
    </div>
  );
}

function ModelField({ id, title, role, value, models, disabled, onChange }: {
  id: string; title: string; role: string; value: string; disabled: boolean;
  models: api.ProviderInfo["models"]; onChange: (id: string) => void;
}) {
  return (
    <div>
      <label htmlFor={id} className="text-sm font-medium text-(--primary-2)">{title}</label>
      <p className="mb-1.5 text-xs text-(--primary-3)">{role}</p>
      <Select id={id} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        {models.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
      </Select>
    </div>
  );
}

function Select({ className = "", ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <div className="relative">
      <select
        className={`w-full cursor-pointer appearance-none rounded-md border border-(--hairline) bg-surface py-2.5 pl-3.5 pr-9 text-sm text-foreground outline-none transition-colors focus:border-(--primary-2) focus:ring-2 focus:ring-(--mark)/60 disabled:cursor-not-allowed disabled:opacity-60 ${className}`}
        {...props}
      />
      <IconChevronDown size={15} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-(--primary-3)" />
    </div>
  );
}
