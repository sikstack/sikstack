"use client";

import type { ChangePasswordResult, PasswordPhase } from "./password-model";
import type { DeleteAccountPhase, DeleteAccountResult } from "./delete-model";

import { ACCOUNT } from "@/content/account";
import { DeletePanel } from "./delete-panel";
import { PasswordPanel } from "./password-panel";

export interface AccountViewProps {
  /** The account's address (`requireIdentity().identity.user.email`). */
  email: string;
  /** The password form's first phase (the design's states; the page opens at rest). */
  password?: PasswordPhase;
  /** The delete dialog open at first, in a phase (the design's states; the page opens with it closed). */
  dialog?: { phase: DeleteAccountPhase; typed?: string } | null;
  /** The sends; by default the BFF routes. */
  change?: (current: string, password: string) => Promise<ChangePasswordResult>;
  remove?: (email: string, password: string) => Promise<DeleteAccountResult>;
  onDeleted?: () => void;
}

/**
 * Account (`/account`, P78, F10; as signed): a system page in the Shell, reached from the account menu. The
 * title, then two panels in the order they change least to most final: Sign-in (the address, Change password) and
 * Delete account (one sentence of what goes, Delete, the typed confirm).
 */
export function AccountView({ email, password, dialog = null, change, remove, onDeleted }: AccountViewProps) {
  return (
    <div className="column">
      <header className="page-top">
        <div className="page-head">
          <div className="page-title">
            <h1>{ACCOUNT.title}</h1>
          </div>
        </div>
      </header>
      <PasswordPanel email={email} phase={password} change={change} />
      <DeletePanel email={email} dialog={dialog} remove={remove} onDeleted={onDeleted} />
    </div>
  );
}
