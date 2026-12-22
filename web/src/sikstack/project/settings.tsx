"use client";

import { useId, useReducer, useState } from "react";

import { flip, visibilityReducer, visibilityToast, type Visibility } from "@/app/(app)/projects/[projectId]/model";
import { PROJECT_HOME } from "@/content/project";
import { Keys, type KeyRow, type MintInput, type MintResult, type RevokeResult } from "@/sikstack/frame";
import { publishToast } from "@/sikstack/shell";
import { Badge, Button, Notice, Panel, PanelBody, PanelHead } from "@/sikstack/ui";
import { plural, type FormatOptions } from "@/lib/format";

// P88-ms.S3's signed design, applied by P88-ms.S4: the page `src/app/(app)/projects/[projectId]/settings/page.tsx`
// (its client part, `project-settings.tsx`) passes the visibility, mint and revoke actions project home had, and
// the delete. Project home keeps the visibility badge alone.
import { SETTINGS } from "@/content/settings";
import { DeleteDialog, type DeletePhase, type DeleteResult } from "@/sikstack/frame/delete-dialog";

// The signed design: Feedback sources (`SourcesPanel`) is one row a source with Remove at its end, as API keys'
// Revoke is, a count in the head, the lead and the pick one measure wide (`./settings.css`); `sourcesInitial` is the
// design's first phase for it. Visibility, API keys and Delete project are as their earlier design signed them.
import "./settings.css";

const W = PROJECT_HOME.head;
const F = SETTINGS.project.sources;

/** Feedback sources' first phase (the design's states; the page opens with none of these). */
export interface SourcesInitial {
  /** The pick's project id. */
  picked?: string;
  /** A write in flight: `add`, or `remove:<id>`. */
  busy?: string | null;
  /** The last write was refused. */
  failed?: boolean;
}

/** A project of the org, as Feedback sources names it. */
export interface SourceRow {
  id: string;
  name: string;
}

/** A Feedback sources write's answer: the sources as they are after it, or a refusal. */
export type SourcesResult = { ok: true; sources: SourceRow[] } | { ok: false };

export interface ProjectSettingsProps {
  project: { id: string; name: string; visibility: Visibility };
  org: string;
  /** The viewer owns the org: the visibility switch, Feedback sources' writes and Delete project are the owner's. */
  owner: boolean;
  keys: readonly KeyRow[];
  /** The projects whose feedback this project's workspace also reads, by name. */
  sources: readonly SourceRow[];
  /** The org's other projects, oldest first (an owner adds one of those not yet a source). */
  projects: readonly SourceRow[];
  addSource: (id: string) => Promise<SourcesResult>;
  removeSource: (id: string) => Promise<SourcesResult>;
  setVisibility: (next: Visibility) => Promise<{ ok: boolean }>;
  mint: (input: MintInput) => Promise<MintResult>;
  revoke: (id: string) => Promise<RevokeResult>;
  /** `DELETE /app/projects/{id} {name}`; on success the page lands on org home. */
  deleteProject: (typed: string) => Promise<DeleteResult>;
  onDeleted: () => void;
  format: FormatOptions;
  /** The delete dialog open at first, in a phase (the design's states; the page opens with it closed). */
  dialog?: { phase: DeletePhase; typed: string } | null;
  /** Feedback sources' first phase (the design's states). */
  sourcesInitial?: SourcesInitial;
}

/**
 * Visibility (project home's head switch, moved here): the badge (what new items start as) and, an owner's, the
 * one button that flips it (Make public, Make private; Saving… at its width), with the note on what it sets. A
 * refusal is the danger notice in the panel, the button ready again; saved, the toast says what it means.
 */
function VisibilityPanel({
  name,
  org,
  visibility,
  owner,
  save,
}: {
  name: string;
  org: string;
  visibility: Visibility;
  owner: boolean;
  save: (next: Visibility) => Promise<{ ok: boolean }>;
}) {
  const [state, dispatch] = useReducer(visibilityReducer, { visibility, phase: "idle" });
  const saving = state.phase === "saving";
  const shown = state.visibility;

  const press = async () => {
    if (saving) return;
    const next = flip(shown);
    dispatch({ type: "press" });
    let ok = false;
    try {
      ok = (await save(next)).ok;
    } catch {
      ok = false;
    }
    dispatch({ type: ok ? "saved" : "refused" });
    if (ok) publishToast(visibilityToast(next, name, org));
  };

  return (
    <Panel aria-label={SETTINGS.project.visibility.heading}>
      <PanelHead>
        <h2>{SETTINGS.project.visibility.heading}</h2>
        {owner ? (
          <Button busy={saving} busyLabel={W.saving} onClick={() => void press()}>
            {shown === "public" ? W.makePrivate : W.makePublic}
          </Button>
        ) : null}
      </PanelHead>
      <PanelBody rule className="stack gap-2">
        {state.phase === "failed" ? (
          <Notice danger role="alert">
            {W.failed}
          </Notice>
        ) : null}
        <div className="cluster gap-3 baseline">
          <Badge>{shown === "public" ? W.badge.public : W.badge.private}</Badge>
          {owner ? <p className="meta">{W.defaultNote}</p> : null}
        </div>
      </PanelBody>
    </Panel>
  );
}

/**
 * Feedback sources: the other projects of the org whose feedback this project's linked workspace also lists
 * (`sikstack agenda-feedback list`). As signed, the panel reads as Members and API keys do. The head names
 * it and counts the sources; the lead says what a source does, one measure wide; the sources are a list of rows, one
 * line each at every width, an owner's Remove at the row's end (quiet, as Revoke and Remove are); under them, an owner's pick
 * of the org's other projects not yet a source and Add, one measure wide. With none, the lead's line says so and no
 * list is drawn. A member reads the list and the line saying who changes it. A write in flight locks the panel (the
 * pick and every button; the one in flight says Adding… or Removing… at its width); a refusal is the danger notice
 * over the lead, the list as it was; done, the toast says what it means.
 */
function SourcesPanel({
  name,
  owner,
  sources,
  projects,
  add,
  remove,
  initial,
}: {
  name: string;
  owner: boolean;
  sources: readonly SourceRow[];
  projects: readonly SourceRow[];
  add: (id: string) => Promise<SourcesResult>;
  remove: (id: string) => Promise<SourcesResult>;
  initial?: SourcesInitial;
}) {
  const [shown, setShown] = useState<readonly SourceRow[]>(sources);
  const [picked, setPicked] = useState(initial?.picked ?? "");
  const [busy, setBusy] = useState<string | null>(initial?.busy ?? null);
  const [failed, setFailed] = useState(initial?.failed ?? false);
  const pickId = useId();
  const held = new Set(shown.map((s) => s.id));
  const open = projects.filter((p) => !held.has(p.id));

  const run = async (key: string, write: () => Promise<SourcesResult>, toast: string) => {
    if (busy !== null) return;
    setBusy(key);
    setFailed(false);
    let answer: SourcesResult = { ok: false };
    try {
      answer = await write();
    } catch {
      answer = { ok: false };
    }
    setBusy(null);
    if (!answer.ok) {
      setFailed(true);
      return;
    }
    setShown(answer.sources);
    setPicked("");
    publishToast(toast);
  };

  const pickedName = open.find((p) => p.id === picked)?.name ?? "";

  return (
    <Panel aria-label={F.heading}>
      <PanelHead>
        <h2 style={{ flex: "1 0 auto" }}>{F.heading}</h2>
        {shown.length > 0 ? <p className="meta">{plural(shown.length, F.unit)}</p> : null}
      </PanelHead>
      <PanelBody rule className="stack gap-2">
        {failed ? (
          <Notice danger role="alert" className="sources-measure">
            {F.failed}
          </Notice>
        ) : null}
        <p className="sources-measure" style={{ overflowWrap: "anywhere" }}>
          {F.lead(name)}
        </p>
        {shown.length === 0 ? <p className="meta">{F.none}</p> : null}
      </PanelBody>
      {shown.length > 0 ? (
        <ul className="sources-list" aria-label={F.heading}>
          {shown.map((source) => (
            <li key={source.id} className="row sources-row">
              <span className="strong" style={{ overflowWrap: "anywhere" }}>
                {source.name}
              </span>
              {owner ? (
                <Button
                  variant="quiet"
                  aria-label={F.removeLabel(source.name)}
                  busy={busy === `remove:${source.id}`}
                  busyLabel={F.removing}
                  disabled={busy !== null}
                  onClick={() => void run(`remove:${source.id}`, () => remove(source.id), F.removed(source.name))}
                >
                  {F.remove}
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
      {!owner ? (
        <PanelBody rule>
          <p className="meta">{F.ownerOnly}</p>
        </PanelBody>
      ) : open.length === 0 ? (
        <PanelBody rule>
          <p className="meta">{F.noOther}</p>
        </PanelBody>
      ) : (
        <form
          className="panel-body has-rule"
          onSubmit={(event) => {
            event.preventDefault();
            if (picked) void run("add", () => add(picked), F.added(pickedName));
          }}
        >
          <div className="form-row sources-measure">
            <div className="field">
              <label className="label" htmlFor={pickId}>
                {F.pick}
              </label>
              <select
                id={pickId}
                className="input"
                value={picked}
                disabled={busy !== null}
                onChange={(event) => setPicked(event.target.value)}
              >
                <option value="">{F.choose}</option>
                {open.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
            <Button type="submit" busy={busy === "add"} busyLabel={F.adding} disabled={!picked || busy !== null}>
              {F.add}
            </Button>
          </div>
        </form>
      )}
    </Panel>
  );
}

/**
 * Project settings (`/projects/<id>/settings`, P88-ms.S3's design): the project's own things, least to most final.
 * The title (Project settings); Visibility (the head switch project home had); API keys (the frame's `Keys`, as
 * project home has them); and, an owner's only, Delete project: one line of what goes, and Delete, which opens the
 * confirm naming what goes with it, the name typed again.
 *
 * A member's view: the badge alone, the keys (a member mints and revokes project keys), no Delete project.
 */
export function ProjectSettingsView({
  project,
  org,
  owner,
  keys,
  sources,
  projects,
  addSource,
  removeSource,
  setVisibility,
  mint,
  revoke,
  deleteProject,
  onDeleted,
  format,
  dialog = null,
  sourcesInitial,
}: ProjectSettingsProps) {
  const [confirm, setConfirm] = useState(dialog);
  const D = SETTINGS.project.delete;
  const C = SETTINGS.confirm;

  return (
    <div className="column">
      <header className="page-top">
        <div className="page-head">
          <div className="page-title">
            <h1>{SETTINGS.project.title}</h1>
          </div>
        </div>
      </header>

      <VisibilityPanel
        name={project.name}
        org={org}
        visibility={project.visibility}
        owner={owner}
        save={setVisibility}
      />

      <Keys scope="project" workspace subject={project.name} rows={keys} mint={mint} revoke={revoke} format={format} />

      <SourcesPanel
        name={project.name}
        owner={owner}
        sources={sources}
        projects={projects}
        add={addSource}
        remove={removeSource}
        initial={sourcesInitial}
      />

      {owner ? (
        <Panel aria-label={D.heading}>
          <PanelHead>
            <h2>{D.heading}</h2>
            <Button
              aria-label={D.openLabel(project.name)}
              onClick={() => setConfirm({ phase: "typing", typed: "" })}
            >
              {D.open}
            </Button>
          </PanelHead>
          <PanelBody rule>
            <p style={{ overflowWrap: "anywhere" }}>{D.text(project.name)}</p>
          </PanelBody>
        </Panel>
      ) : null}

      {owner && confirm ? (
        <DeleteDialog
          name={project.name}
          text={C.projectText}
          confirm={C.deleteProject}
          remove={deleteProject}
          onDeleted={() => {
            setConfirm(null);
            onDeleted();
          }}
          onClose={() => setConfirm(null)}
          refusal={(reason) =>
            reason === "tracked_path"
              ? C.refused.tracked_path(project.name)
              : reason === "install_feedback"
                ? C.refused.install_feedback(project.name)
                : C.refused.tenant_one(org)
          }
          phase={confirm.phase}
          typed={confirm.typed}
        />
      ) : null}
    </div>
  );
}
