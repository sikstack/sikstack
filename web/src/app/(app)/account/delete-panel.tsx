"use client";

import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";

import { Dialog, DialogActions } from "@/sikstack/frame/dialog";
import { Button, Field, FieldError, Label, Notice, Panel, PanelBody, PanelHead } from "@/sikstack/ui";

import {
  emailMatches,
  emailWrong,
  sendAccountDelete,
  STANDING,
  type DeleteAccountPhase,
  type DeleteAccountResult,
} from "./delete-model";

import { ACCOUNT } from "@/content/account";
import "./account.css";

const D = ACCOUNT.delete;

export interface DeletePanelProps {
  /** The account's email: the one to type again. */
  email: string;
  /** The send; by default the BFF route (`sendAccountDelete`). */
  remove?: (email: string, password: string) => Promise<DeleteAccountResult>;
  /** Where a deleted account goes; by default the sign-in page, signed out (the BFF cleared the cookie). */
  onDeleted?: () => void;
  /** The dialog's first state (the tests' and the verify run's); the page opens it closed. */
  dialog?: { phase: DeleteAccountPhase; typed?: string } | null;
}

/**
 * Delete account (`/account`), the page's last panel: the head with its Delete account button and one sentence of
 * what goes. The button opens the confirm, the org delete's dialog pattern (`DeleteDialog`) with the account's email
 * typed again and its password: the danger button is ready only while the email matches and a password is given;
 * an email that can no longer match is its field's error, as is the API's `email`; a wrong password is the password
 * field's error and empties it. The API's standing refusals (`only_owner`, `tenant_one`, `install_feedback`) are the
 * danger notice with what to do, and the button stays off; so does every failure after which the session is gone
 * (`restored`, `incomplete`, `unconfirmed`, `signed_out`: each notice says what happened and the path that works,
 * signing in again or info@sikstack.com, never only "try again"). The limit and `failed` (nothing changed) are the
 * notice, the button ready again. Deleting: the button says Deleting… at its width, the fields and Cancel wait, Escape does nothing. Deleted:
 * the BFF has cleared the session cookie, and the page goes to sign-in.
 */
export function DeletePanel({ email, remove = sendAccountDelete, onDeleted, dialog = null }: DeletePanelProps) {
  const router = useRouter();
  const [open, setOpen] = useState(dialog !== null);
  const done =
    onDeleted ??
    (() => {
      router.replace("/login");
      router.refresh();
    });

  return (
    <>
      <Panel aria-label={D.heading}>
        <PanelHead>
          <h2>{D.heading}</h2>
          <Button aria-label={D.openLabel} onClick={() => setOpen(true)}>
            {D.open}
          </Button>
        </PanelHead>
        <PanelBody rule>
          <p className="account-text">{D.text}</p>
        </PanelBody>
      </Panel>
      {open ? (
        <DeleteAccountDialog
          email={email}
          remove={remove}
          onDeleted={done}
          onClose={() => setOpen(false)}
          phase={dialog?.phase}
          typed={dialog?.typed}
        />
      ) : null}
    </>
  );
}

/** The danger notice a phase shows (the field errors aside): a standing refusal, the limit, or a failure. */
function noticeFor(phase: DeleteAccountPhase): string | null {
  switch (phase) {
    case "only_owner":
    case "tenant_one":
    case "install_feedback":
      return D.refused[phase];
    case "limited":
    case "failed":
    case "restored":
    case "incomplete":
    case "unconfirmed":
      return D[phase];
    case "signed_out":
      return D.signedOut;
    default:
      return null;
  }
}

interface DeleteAccountDialogProps {
  email: string;
  remove: (email: string, password: string) => Promise<DeleteAccountResult>;
  onDeleted: () => void;
  onClose: () => void;
  phase?: DeleteAccountPhase;
  typed?: string;
}

function DeleteAccountDialog({
  email,
  remove,
  onDeleted,
  onClose,
  phase: initialPhase = "typing",
  typed: initialTyped = "",
}: DeleteAccountDialogProps) {
  const uid = useId();
  const [phase, setPhase] = useState<DeleteAccountPhase>(initialPhase);
  const [typed, setTyped] = useState(initialTyped);
  const [password, setPassword] = useState("");
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);

  const busy = phase === "deleting";
  const standing = STANDING.has(phase);
  const matches = emailMatches(typed, email);
  const wrongEmail = phase === "email" || emailWrong(typed, email);
  const wrongPassword = phase === "password";
  const ready = matches && password.length > 0;
  const ids = {
    email: `${uid}-email`,
    emailError: `${uid}-email-error`,
    password: `${uid}-password`,
    passwordError: `${uid}-password-error`,
    notice: `${uid}-notice`,
  };
  const notice = noticeFor(phase);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy || standing || !ready) return;
    setPhase("deleting");
    let result: DeleteAccountResult;
    try {
      result = await remove(typed.trim(), password);
    } catch {
      result = { ok: false, reason: "failed" };
    }
    if (result.ok) {
      onDeleted();
      return;
    }
    // A refused password is never kept in the field, as sign-in's.
    if (result.reason === "password") setPassword("");
    setPhase(result.reason);
  };

  // An answer that keeps the dialog open puts focus back where it can be fixed: the password after `password`, else
  // the email. Both fields are disabled while deleting, so this runs once the answer's phase renders.
  useEffect(() => {
    if (phase === "password") passwordRef.current?.focus();
    else if (phase !== "typing" && phase !== "deleting") emailRef.current?.focus();
  }, [phase]);

  return (
    <Dialog label={D.title} initialFocus={emailRef} locked={busy} onClose={onClose}>
      <h2>{D.title}</h2>
      <p>{D.lead}</p>
      <form className="stack gap-4" noValidate onSubmit={(e) => void submit(e)}>
        {notice ? (
          <Notice danger role="alert" id={ids.notice}>
            {notice}
          </Notice>
        ) : null}
        <Field>
          <Label htmlFor={ids.email}>{D.email}</Label>
          <input
            ref={emailRef}
            className="input"
            id={ids.email}
            type="email"
            name="confirm-email"
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            value={typed}
            disabled={busy}
            aria-invalid={wrongEmail ? "true" : undefined}
            aria-describedby={wrongEmail ? ids.emailError : notice ? ids.notice : undefined}
            onChange={(e) => {
              setTyped(e.target.value);
              if (phase === "email" || phase === "failed" || phase === "limited") setPhase("typing");
            }}
          />
          {wrongEmail ? (
            <FieldError role="alert" id={ids.emailError}>
              {D.refused.email}
            </FieldError>
          ) : null}
        </Field>
        <Field>
          <Label htmlFor={ids.password}>{D.password}</Label>
          <input
            ref={passwordRef}
            className="input"
            id={ids.password}
            type="password"
            name="current-password"
            autoComplete="current-password"
            value={password}
            disabled={busy}
            aria-invalid={wrongPassword ? "true" : undefined}
            aria-describedby={wrongPassword ? ids.passwordError : undefined}
            onChange={(e) => {
              setPassword(e.target.value);
              if (phase === "password" || phase === "failed" || phase === "limited") setPhase("typing");
            }}
          />
          {wrongPassword ? (
            <FieldError role="alert" id={ids.passwordError}>
              {D.refused.password}
            </FieldError>
          ) : null}
        </Field>
        <DialogActions>
          <Button disabled={busy} onClick={onClose}>
            {D.cancel}
          </Button>
          <Button
            type="submit"
            variant="danger"
            disabled={!busy && (standing || !ready)}
            busy={busy}
            busyLabel={D.deleting}
          >
            {D.confirm}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
