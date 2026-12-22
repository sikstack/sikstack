"use client";

import { useEffect } from "react";

import type { DeleteAccountPhase, DeleteAccountResult } from "@/app/(app)/account/delete-model";
import type { ChangePasswordResult, PasswordPhase } from "@/app/(app)/account/password-model";
import { publishToast } from "@/sikstack/shell";

import { AccountView } from "@/app/(app)/account/account-view";
import { ACCOUNT } from "@/content/account";

import { CURRENT_ORG, ME as ACCOUNT_EMAIL, OTHER_ORGS } from "./org-data";
import { OrgFrame } from "./org-screens";
import { ACCOUNT_STATES } from "./page-states";
import { StatePage } from "./states";

/**
 * The account page (`/account`): production's route draws the session's address; the design draws the recording's
 * sample account (`design@example.invalid`, the Shell's account menu's too). Each state sets the Sign-in form's or the
 * delete dialog's first phase; the panels then run as production's do, their sends answered in the browser.
 */
type AccountState = (typeof ACCOUNT_STATES.list)[number]["key"];

const wait = <T,>(ms: number, value: T) => new Promise<T>((resolve) => setTimeout(() => resolve(value), ms));
/** The design's sends: a password change goes through; a delete is refused as the state says, else done. */
const designChange = (): Promise<ChangePasswordResult> => wait(700, { ok: true });
const designRemove = (): Promise<DeleteAccountResult> => wait(900, { ok: true });

interface AccountSetup {
  password?: PasswordPhase;
  dialog?: { phase: DeleteAccountPhase; typed?: string };
  toast?: string;
  menu?: boolean;
}

function setup(state: AccountState): AccountSetup {
  switch (state) {
    case "rest":
      return {};
    case "account-menu":
      return { menu: true };
    case "change":
      return { password: "change" };
    case "current-wrong":
      return { password: "current" };
    case "short":
      return { password: "short" };
    case "saving":
      return { password: "saving" };
    case "limited":
      return { password: "limited" };
    case "failed":
      return { password: "failed" };
    case "changed":
      return { toast: ACCOUNT.password.changed };
    case "delete-open":
      return { dialog: { phase: "typing", typed: "" } };
    case "delete-email-wrong":
      return { dialog: { phase: "typing", typed: "design@example.com" } };
    case "delete-password":
      return { dialog: { phase: "password", typed: ACCOUNT_EMAIL } };
    case "deleting":
      return { dialog: { phase: "deleting", typed: ACCOUNT_EMAIL } };
    case "only-owner":
      return { dialog: { phase: "only_owner", typed: ACCOUNT_EMAIL } };
    case "delete-failed":
      return { dialog: { phase: "failed", typed: ACCOUNT_EMAIL } };
    case "unconfirmed":
      return { dialog: { phase: "unconfirmed", typed: ACCOUNT_EMAIL } };
  }
}

/** Opens the account menu as a click would (the Shell keeps it in its own state). */
function OpenAccountMenu() {
  useEffect(() => {
    const trigger = document.querySelector<HTMLButtonElement>('[data-shell-menu="account"] > button');
    if (trigger?.getAttribute("aria-expanded") === "false") trigger.click();
  }, []);
  return null;
}

function Toast({ text }: { text: string }) {
  useEffect(() => {
    publishToast(text);
  }, [text]);
  return null;
}

export function AccountRoute() {
  return (
    <StatePage states={ACCOUNT_STATES}>
      {(state: AccountState) => {
        const s = setup(state);
        return (
          <OrgFrame orgs={[CURRENT_ORG, ...OTHER_ORGS]}>
            {s.menu ? <OpenAccountMenu /> : null}
            {s.toast ? <Toast text={s.toast} /> : null}
            <AccountView
              key={state}
              email={ACCOUNT_EMAIL}
              password={s.password}
              dialog={s.dialog ?? null}
              change={designChange}
              remove={designRemove}
              onDeleted={() => publishToast("The design does not sign out: production goes to sign-in here.")}
            />
          </OrgFrame>
        );
      }}
    </StatePage>
  );
}
