"use client";
// Profile and settings on one page: profile details with a save bar that slides
// in when something changed, the model provider (free tier or your own key),
// study stats and badges, password, and a guarded "delete all my data".
import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, MotionConfig } from "framer-motion";
import { useRequireAuth } from "@/lib/auth";
import * as api from "@/lib/api";
import { NavBar } from "@/components/NavBar";
import { ProviderSettings } from "@/components/ProviderSettings";
import { Dialog, EASE } from "@/components/Dialog";
import { Button, Input, Card, Spinner } from "@/components/ui";
import { IconCamera, IconTrash, IconAward, IconLock, IconCheck, IconAlertTriangle } from "@/components/icons";

// Read an image File, draw it centre-cropped into a square canvas, and return a
// compressed JPEG data URL, small enough to store in the profile row.
function fileToAvatarDataUrl(file: File, size = 256): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Could not read file"));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error("Invalid image"));
      img.onload = () => {
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = size;
        const ctx = canvas.getContext("2d");
        if (!ctx) return reject(new Error("Canvas unsupported"));
        const scale = Math.max(size / img.width, size / img.height);
        const w = img.width * scale, h = img.height * scale;
        ctx.drawImage(img, (size - w) / 2, (size - h) / 2, w, h);
        resolve(canvas.toDataURL("image/jpeg", 0.85));
      };
      img.src = reader.result as string;
    };
    reader.readAsDataURL(file);
  });
}

function initials(name: string | null, email: string) {
  const words = (name || email.split("@")[0]).trim().split(/\s+/);
  return ((words[0]?.[0] ?? "?") + (words[1]?.[0] ?? "")).toUpperCase();
}

export default function ProfilePage() {
  const { token, user, setUser, loading } = useRequireAuth();

  const [nameDraft, setName] = useState<string>();
  const name = nameDraft ?? user?.name ?? "";
  const [institutionDraft, setInstitution] = useState<string>();
  const institution = institutionDraft ?? user?.institution ?? "";
  const [pictureDraft, setPicture] = useState<string>();
  const picture = pictureDraft ?? user?.picture ?? "";
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState(false);
  const [saveErr, setSaveErr] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [stats, setStats] = useState<api.Stats | null>(null);
  const [statsFailed, setStatsFailed] = useState(false);
  // Bumped after "Delete all my data" so the provider section re-reads the free tier.
  const [wipes, setWipes] = useState(0);

  const fetchStats = useCallback(() => {
    if (!token) return;
    api.getStats(token)
      .then((s) => { setStats(s); setStatsFailed(false); })
      .catch(() => setStatsFailed(true));
  }, [token]);

  const loadStats = () => {
    setStatsFailed(false); // show the skeleton again while retrying
    fetchStats();
  };

  useEffect(() => {
    fetchStats();
  }, [fetchStats]);

  if (loading || !token || !user) {
    return (
      <div className="grid flex-1 place-items-center">
        <Spinner />
      </div>
    );
  }

  const dirty =
    name !== (user.name || "") ||
    institution !== (user.institution || "") ||
    picture !== (user.picture || "");

  function discard() {
    setName(undefined);
    setInstitution(undefined);
    setPicture(undefined);
    setSaveErr(null);
  }

  async function onPickFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // allow re-selecting the same file
    if (!file) return;
    setSaveErr(null);
    if (!file.type.startsWith("image/")) return setSaveErr("Please choose an image file.");
    if (file.size > 8 * 1024 * 1024) return setSaveErr("Image is too large (max 8 MB).");
    try {
      setPicture(await fileToAvatarDataUrl(file));
    } catch (err) {
      setSaveErr(err instanceof Error ? err.message : "Could not process image");
    }
  }

  async function saveProfile() {
    if (!token) return;
    setSaving(true);
    setSavedMsg(false);
    setSaveErr(null);
    try {
      const updated = await api.updateProfile(token, { name, institution, picture });
      setUser({ ...updated });
      setName(undefined);
      setInstitution(undefined);
      setPicture(undefined);
      setSavedMsg(true);
      setTimeout(() => setSavedMsg(false), 2500);
    } catch (e) {
      setSaveErr(e instanceof Error ? e.message : "Couldn't save");
    } finally {
      setSaving(false);
    }
  }

  const strip: [string, string | number][] = stats ? [
    ["Questions asked", stats.questions_asked],
    ["Documents", stats.documents_uploaded],
    ["Quizzes taken", stats.quizzes_taken],
    ["Best quiz score", `${stats.highest_score_pct}%`],
    ["Longest streak", stats.longest_streak],
    ["Current streak", stats.current_streak],
  ] : [];

  return (
    <MotionConfig reducedMotion="user">
      <NavBar />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-8 pb-28">
        <h1 className="mb-6 font-display text-3xl font-bold tracking-tight text-foreground">Profile &amp; settings</h1>

        <Section title="Profile">
          <div className="flex flex-col gap-5 sm:flex-row">
            <div className="flex flex-col items-center gap-2">
              <button type="button" onClick={() => fileRef.current?.click()} aria-label="Upload a new photo"
                className="group relative grid h-24 w-24 cursor-pointer place-items-center overflow-hidden rounded-full border border-(--hairline) bg-(--soft)">
                {picture ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={picture} alt="" className="h-full w-full object-cover" />
                ) : (
                  <span className="font-display text-2xl font-semibold text-(--primary-2)">{initials(name, user.email)}</span>
                )}
                <span className="absolute inset-0 grid place-items-center bg-black/45 text-white opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
                  <IconCamera size={22} />
                </span>
              </button>
              {picture && (
                <button onClick={() => setPicture("")}
                  className="inline-flex cursor-pointer items-center gap-1 text-xs font-medium text-(--primary-3) hover:text-pen">
                  <IconTrash size={12} /> Remove photo
                </button>
              )}
              <input ref={fileRef} type="file" accept="image/*" className="hidden" tabIndex={-1} onChange={onPickFile} />
            </div>
            <div className="flex-1 space-y-4">
              <Field label="Display name">
                <Input value={name} maxLength={100} autoComplete="name" onChange={(e) => setName(e.target.value)} placeholder="Your name" />
              </Field>
              <Field label="Email">
                <Input value={user.email} readOnly className="text-(--primary-3)" />
              </Field>
              <Field label="Institution or course">
                <Input value={institution} maxLength={200} onChange={(e) => setInstitution(e.target.value)}
                  placeholder="e.g. B.Tech CSE, 2nd year" />
              </Field>
            </div>
          </div>
        </Section>

        <Section id="model-provider" title="Model provider">
          <ProviderSettings key={wipes} token={token} />
        </Section>

        <Section title="Study stats">
          {!stats && statsFailed ? (
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-sm text-(--primary-3)">Couldn&apos;t load your study stats.</p>
              <Button variant="ghost" onClick={loadStats}>Try again</Button>
            </div>
          ) : !stats ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="skeleton h-12" />)}
            </div>
          ) : (
            <>
              <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
                {strip.map(([label, value]) => (
                  <div key={label} className="flex flex-col-reverse">
                    <dt className="text-xs text-(--primary-3)">{label}</dt>
                    <dd className="font-mono text-xl font-semibold text-foreground">{value}</dd>
                  </div>
                ))}
              </dl>
              <p className="mt-4 text-xs text-(--primary-3)">
                Member since {new Date(stats.member_since).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" })}
              </p>
              <div className="mt-4 border-t border-(--hairline) pt-4">
                <p className="mb-2 font-mono text-[11px] uppercase tracking-wider text-(--primary-3)">Achievements</p>
                {stats.badges.length === 0 ? (
                  <p className="text-sm text-(--primary-3)">No badges yet. Upload documents, ask questions and take quizzes to earn them.</p>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    {stats.badges.map((b) => (
                      <span key={b.name} title={b.description}
                        className="inline-flex items-center gap-1.5 rounded-full border border-(--hairline) bg-(--soft) px-3 py-1 text-sm font-medium text-foreground">
                        <IconAward size={14} /> {b.name}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </Section>

        <Section title="Security">
          <ChangePasswordForm token={token} />
        </Section>

        <Section title="Danger zone" danger>
          <DangerZone token={token} onDeleted={() => { setWipes((n) => n + 1); loadStats(); }} />
        </Section>
      </main>

      <AnimatePresence>
        {(dirty || savedMsg || saveErr) && (
          <motion.div key="save" initial={{ y: "100%" }} animate={{ y: 0 }} exit={{ y: "100%" }}
            transition={{ duration: 0.3, ease: EASE }}
            className="fixed inset-x-0 bottom-0 z-20 border-t border-(--hairline) bg-surface/95 backdrop-blur">
            <div className="mx-auto flex max-w-3xl items-center justify-end gap-3 px-4 py-3" aria-live="polite">
              {saveErr && <span role="alert" className="mr-auto text-sm text-pen">{saveErr}</span>}
              {savedMsg && <span className="inline-flex items-center gap-1 text-sm text-foreground"><IconCheck size={15} /> Saved</span>}
              {dirty && <Button variant="ghost" onClick={discard}>Discard</Button>}
              <Button onClick={saveProfile} disabled={saving || !dirty}>
                {saving ? <Spinner /> : "Save changes"}
              </Button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </MotionConfig>
  );
}

function Section({ id, title, danger, children }: {
  id?: string; title: string; danger?: boolean; children: React.ReactNode;
}) {
  return (
    <section id={id} className="mb-8 scroll-mt-20">
      <h2 className={`mb-3 font-mono text-[11px] font-medium uppercase tracking-wider ${danger ? "text-pen" : "text-(--primary-3)"}`}>
        {title}
      </h2>
      <Card className={`p-5 ${danger ? "border-(--pen)/30!" : ""}`}>{children}</Card>
    </section>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-sm font-medium text-(--primary-2)">{label}</span>
      {children}
    </label>
  );
}

function ChangePasswordForm({ token }: { token: string }) {
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  async function submit() {
    setMsg(null);
    if (next.length < 6) return setMsg("New password must be at least 6 characters.");
    if (next !== confirm) return setMsg("New passwords don't match.");
    setBusy(true);
    try {
      await api.changePassword(token, cur, next);
      window.location.replace("/login?changed=1");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Couldn't change the password");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="max-w-sm space-y-3">
      <Input type="password" aria-label="Current password" autoComplete="current-password" placeholder="Current password"
        value={cur} onChange={(e) => setCur(e.target.value)} />
      <Input type="password" aria-label="New password" autoComplete="new-password" placeholder="New password"
        value={next} onChange={(e) => setNext(e.target.value)} />
      <Input type="password" aria-label="Confirm new password" autoComplete="new-password" placeholder="Confirm new password"
        value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      {msg && <p role="alert" className="text-sm text-pen">{msg}</p>}
      <Button onClick={submit} disabled={busy || !cur || !next}>
        {busy ? <Spinner /> : <><IconLock size={16} /> Change password</>}
      </Button>
      <p className="text-xs text-(--primary-3)">If you signed up with Google, you don&apos;t have a password to change.</p>
    </div>
  );
}

function DangerZone({ token, onDeleted }: { token: string; onDeleted: () => void }) {
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function close() {
    if (busy) return;
    setOpen(false);
    setConfirm("");
    setError(null);
  }

  async function wipe() {
    if (busy || confirm !== "DELETE") return;
    setBusy(true);
    setError(null);
    try {
      await api.deleteAllData(token);
      setDone(true);
      setOpen(false);
      setConfirm("");
      onDeleted();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't delete your data. Nothing was removed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <p className="mb-3 text-sm text-(--primary-2)">
        Permanently delete <strong>all</strong> your courses, documents, conversations, quiz history and saved API
        keys. Your account stays, but this cannot be undone.
      </p>
      {done && <p role="status" className="mb-3 text-sm text-foreground">All your data has been deleted.</p>}
      <Button variant="danger" className="border border-(--pen)/30" onClick={() => setOpen(true)}>
        <IconTrash size={16} /> Delete all my data
      </Button>

      <Dialog open={open} onClose={close} title="Delete all your data?"
        icon={<IconAlertTriangle size={17} className="text-pen" />}
        footer={
          <>
            <Button variant="secondary" onClick={close} disabled={busy}>Cancel</Button>
            <Button variant="danger" className="border border-(--pen)/30" disabled={confirm !== "DELETE" || busy} onClick={wipe}>
              {busy ? <Spinner /> : "Delete everything"}
            </Button>
          </>
        }>
        <div className="space-y-3 px-5 py-4">
          <p className="text-sm text-(--primary-2)">
            This deletes everything you&apos;ve uploaded and created. Type <strong className="font-mono">DELETE</strong> to confirm.
          </p>
          <Input data-autofocus aria-label="Type DELETE to confirm" value={confirm} autoComplete="off"
            onChange={(e) => setConfirm(e.target.value)} onKeyDown={(e) => e.key === "Enter" && wipe()}
            placeholder="DELETE" />
          {error && <p role="alert" className="pen-note rounded-r-md px-3 py-2 text-sm">{error}</p>}
        </div>
      </Dialog>
    </>
  );
}
