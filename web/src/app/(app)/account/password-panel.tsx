"use client";

import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { publishToast } from "@/sikstack/shell";
import { Button, Cluster, Field, FieldError, Hint, Label, Notice, Panel, PanelBody, PanelHead } from "@/sikstack/ui";

import {
  checkPasswordChange,
  phaseAfterChange,
  sendPasswordChange,
  type ChangePasswordResult,
  type PasswordPhase,
} from "./password-model";

import { ACCOUNT } from "@/content/account";
import "./account.css";

const P = ACCOUNT.password;
const N = ACCOUNT.signIn;

export interface PasswordPanelProps {
  /** The account's address: the panel's one value, and the form's username for a password manager. */
  email: string;
  /** The send; by default the BFF route (`sendPasswordChange`). */
  change?: (current: string, password: string) => Promise<ChangePasswordResult>;
  /** The form's first phase (the design's states; the page opens at rest). */
  phase?: PasswordPhase;
}

/**
 * Sign-in (`/account`; P78's Email and Password panels, one panel in the signed design): the head (Sign-in, and
 * Change password while at rest), then the address the account signs in with. Change password opens the form under
 * the address (Current password, New password with sign-up's hint, Cancel, Save), one measure wide; Escape or Cancel
 * closes it and puts focus back on Change password. An empty or wrong current password is that field's
 * error; a short new one is its field's; the limit and a send with no answer are the notice over the fields. A failing
 * answer empties both fields. The send is the BFF route `/api/auth/password` (never a server action, whose arguments
 * `next dev` logs). Saving: Save's label swaps at its width, the fields and Cancel wait, Escape does nothing. Changed:
 * the panel rests and the toast says the other sessions are signed out.
 */
export function PasswordPanel({ email, change = sendPasswordChange, phase: initialPhase = "rest" }: PasswordPanelProps) {
  const uid = useId();
  const [phase, setPhase] = useState<PasswordPhase>(initialPhase);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const changeRef = useRef<HTMLButtonElement>(null);
  const currentRef = useRef<HTMLInputElement>(null);
  const nextRef = useRef<HTMLInputElement>(null);
  const focus = useRef<"current" | "next" | "change" | null>(null);

  useEffect(() => {
    if (focus.current === "current") currentRef.current?.focus();
    if (focus.current === "next") nextRef.current?.focus();
    if (focus.current === "change") changeRef.current?.focus();
    focus.current = null;
  }, [phase]);

  const busy = phase === "saving";
  const ids = {
    email: `${uid}-email`,
    current: `${uid}-current`,
    currentError: `${uid}-current-error`,
    next: `${uid}-next`,
    nextError: `${uid}-next-error`,
    hint: `${uid}-hint`,
    notice: `${uid}-notice`,
  };
  const notice = phase === "limited" ? P.limited : phase === "failed" ? P.failed : null;

  const rest = () => {
    setCurrent("");
    setNext("");
    focus.current = "change";
    setPhase("rest");
  };

  const onKeyDown = (event: KeyboardEvent<HTMLFormElement>) => {
    if (event.key !== "Escape" || busy) return;
    event.preventDefault();
    rest();
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    const refused = checkPasswordChange(current, next);
    if (refused) {
      focus.current = refused === "current" ? "current" : "next";
      setPhase(refused);
      return;
    }
    setPhase("saving");
    let result: ChangePasswordResult;
    try {
      result = await change(current, next);
    } catch {
      result = { ok: false, reason: "failed" };
    }
    const after = phaseAfterChange(result);
    if (after === "rest") {
      publishToast(P.changed);
      rest();
      return;
    }
    // A failing answer clears both passwords, as sign-in's does.
    setCurrent("");
    setNext("");
    focus.current = after === "short" ? "next" : "current";
    setPhase(after);
  };

  return (
    <Panel aria-label={N.heading}>
      <PanelHead>
        <h2>{N.heading}</h2>
        {phase === "rest" ? (
          <Button
            ref={changeRef}
            aria-expanded={false}
            onClick={() => {
              focus.current = "current";
              setPhase("change");
            }}
          >
            {N.change}
          </Button>
        ) : null}
      </PanelHead>
      <PanelBody rule>
        <p className="strong" id={ids.email} style={{ overflowWrap: "anywhere" }}>
          {email}
        </p>
      </PanelBody>
      {phase === "rest" ? null : (
        <form
          className="panel-body has-rule account-form stack gap-4"
          aria-label={N.formLabel}
          noValidate
          onKeyDown={onKeyDown}
          onSubmit={(e) => void submit(e)}
        >
          {/* The account's address for a password manager, which saves the new password under it. */}
          <input type="email" name="username" autoComplete="username" value={email} readOnly hidden />
          {notice !== null ? (
            <Notice danger role="alert" id={ids.notice}>
              {notice}
            </Notice>
          ) : null}
          <Field>
            <Label htmlFor={ids.current}>{P.current}</Label>
            <input
              ref={currentRef}
              className="input"
              id={ids.current}
              type="password"
              name="current-password"
              autoComplete="current-password"
              value={current}
              disabled={busy}
              aria-invalid={phase === "current" ? "true" : undefined}
              aria-describedby={phase === "current" ? ids.currentError : notice ? ids.notice : undefined}
              onChange={(e) => {
                setCurrent(e.target.value);
                if (phase === "current") setPhase("change");
              }}
            />
            {phase === "current" ? (
              <FieldError role="alert" id={ids.currentError}>
                {P.errors.current}
              </FieldError>
            ) : null}
          </Field>
          <Field>
            <Label htmlFor={ids.next}>{P.next}</Label>
            <input
              ref={nextRef}
              className="input"
              id={ids.next}
              type="password"
              name="new-password"
              autoComplete="new-password"
              value={next}
              disabled={busy}
              aria-invalid={phase === "short" ? "true" : undefined}
              aria-describedby={phase === "short" ? `${ids.nextError} ${ids.hint}` : ids.hint}
              onChange={(e) => {
                setNext(e.target.value);
                if (phase === "short") setPhase("change");
              }}
            />
            {phase === "short" ? (
              <FieldError role="alert" id={ids.nextError}>
                {P.errors.short}
              </FieldError>
            ) : null}
            <Hint id={ids.hint}>{P.hint}</Hint>
          </Field>
          <Cluster className="to-end">
            <Button disabled={busy} onClick={rest}>
              {P.cancel}
            </Button>
            <Button type="submit" variant="primary" busy={busy} busyLabel={P.saving}>
              {P.save}
            </Button>
          </Cluster>
        </form>
      )}
    </Panel>
  );
}
