// ── sikstack's account page (`/account`, P78, F10) ─────────────────────────────────────────────
// No design round (built on the settled look): the org home's panel pattern, the in-place form of its Org name
// panel. Reached from the account menu. English chrome in sentence case.
//
// The signed design: Email and Password are one panel, Sign-in; Delete account's button reads Delete, as Delete
// org's and Delete project's do, with its label naming what goes.

export const ACCOUNT = {
  title: "Account",
  /** The account menu's link to this page. */
  menuLink: "Account",
  email: {
    heading: "Email",
  },
  /** Sign-in: the address the account signs in with, and Change password beside it. */
  signIn: {
    heading: "Sign-in",
    change: "Change password",
    /** The form's accessible name. */
    formLabel: "Change password",
  },
  password: {
    heading: "Password",
    change: "Change",
    current: "Current password",
    next: "New password",
    hint: "Use at least 8 characters.",
    cancel: "Cancel",
    save: "Save",
    saving: "Saving…",
    errors: {
      /** Empty, or the API's `current` refusal. */
      current: "The current password is not right.",
      short: "Enter a password of at least 8 characters.",
    },
    limited: "Too many attempts. Wait a few minutes and try again.",
    failed: "Could not change the password. Try again.",
    /** The toast once it is changed. */
    changed: "Password changed. Other sessions are signed out.",
  },
  /**
   * Delete account: the danger panel at the page's end and its confirm, the org delete's dialog
   * pattern with the email typed again and the password. The refusals are the API's reasons
   * (`DELETE /app/account`, `server/account_api.py`), each saying what to do.
   */
  delete: {
    heading: "Delete account",
    open: "Delete",
    openLabel: "Delete your account",
    text: "Your account goes for good: your sign-in, your reading and review progress, and every org only you are in, with all its projects. Orgs you share stay, with what you added to them. There is no trash.",
    title: "Delete your account?",
    lead: "This can't be undone. Type your email and your password to confirm.",
    email: "Email",
    password: "Password",
    cancel: "Cancel",
    confirm: "Delete account",
    deleting: "Deleting…",
    refused: {
      /** 409 `email`, or the typed email can no longer match. */
      email: "Type your account's email exactly.",
      /** 403 `password`, or an empty password. */
      password: "The password is not right.",
      /** 409 `only_owner`. */
      only_owner:
        "You are the only owner of an org that has other members. In its Org settings, make one of them an owner or remove them, then try again.",
      /** 409 `tenant_one`. */
      tenant_one: "This account owns this server's own org. It can't be deleted here.",
      /** 409 `install_feedback`. */
      install_feedback: "This account owns the org that receives this server's install feedback. It can't be deleted here.",
    },
    limited: "Too many attempts. Wait a few minutes and try again.",
    /** 503 `failed`: before the delete began, nothing changed and the session stands. */
    failed: "Could not delete the account. Try again.",
    /** 503 `restored`: the delete began, failed, and gave the account back; the session ended. */
    restored:
      "Could not finish deleting the account. It is still yours, but you were signed out, and orgs only you were in may already be deleted. Sign in again, then try again.",
    /** 503 `incomplete`: the delete began and did not finish; the account is kept so that no one can sign in to it. */
    incomplete:
      "Your account could not be fully deleted. Your orgs and their content may already be deleted, and you can no longer sign in. Write to info@sikstack.com from this address and we will finish deleting it.",
    /** No answer came back (the edge's 504 or 502, the connection lost): the delete may have run on. */
    unconfirmed:
      "We could not confirm the delete: it may have finished. Try signing in. If you still can, write to info@sikstack.com and we will finish it.",
    /** 401: the session has ended. */
    signedOut: "You were signed out. Sign in again, then try again.",
  },
} as const;
