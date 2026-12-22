"use client";

import {
  createContext,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";

import { ADD } from "@/content/feedback-agenda";
import { notOfferedText } from "@/lib/feedback/agenda";
import { PICK } from "@/content/workspace/agenda-thread";
import { Dialog, DialogActions } from "@/sikstack/frame/dialog";
import { Button } from "@/sikstack/ui/button";
import { Notice } from "@/sikstack/ui/field";

import {
  answer,
  ask,
  cancel,
  focusBack,
  isLocked,
  isOpen,
  NEW_ITEM,
  rereadsState,
  send,
  settle,
  type AddAnswer,
  type AddPhase,
  type AgendaHeld,
  type AgendaPartItem,
  type AgendaPick,
  type PickItem,
} from "./model";
import { useStateReread } from "../state/control";
import { AddedToAgenda, AgendaPart } from "./part";

/**
 * Add to agenda (`FeedbackItemSend.dc.html`; `result.md` § The add to the agenda; frame.md F143, F341
 * to F344), the client island for a record whose add is offered. `AgendaScope` holds the add's phase
 * and the item it filed and wraps the whole item, so its two places read one state: `AgendaHeadEnd`
 * at the head's end (the button and its confirm, then `Added to agenda`) and `AgendaSlot` between
 * Comment and Details (the Agenda part, once added). The page mounts the scope only when `canAdd`
 * offers the add (its project's workspace is linked) and the record is on no item yet.
 *
 * The confirm is the frame's `Dialog` (`dialog.dlg`, `showModal()`): it opens on Cancel; Cancel and
 * Escape close it and return focus to the button; while the add is in flight Cancel is disabled,
 * Escape does nothing and the primary reads `Adding…` in a swap; a failure keeps it open with the
 * notice; a success closes it, the head reads `Added to agenda` and focus lands once on that status; a
 * refused add settled `held` closes it with the head's end empty, and focus lands once on the Agenda
 * part's sentence naming the agenda that holds the piece.
 *
 * P61-e9: the confirm is a choice, **Add it to**: **A new item** (checked first,
 * the signed add) or one of the agenda's items not ended (`pickable`), one radio each, id and title; the sentence
 * under it follows the choice. The add files the feedback where it was picked and answers every item it is on now.
 */
export interface AgendaScopeProps {
  /** The project's name: the confirm's title says it. */
  project: string;
  /** The add: files the record where it was picked (`POST /app/feedback/{id}/agenda {item?}`) and answers the
   * items it is on now (`GET …/agenda`), or `{refused}`, the server's sentence for a 409, with what the agenda read
   * said after it (`settle`: the items it is on, the agenda that holds it, else the notice says the sentence). */
  add?: (pick: AgendaPick) => Promise<AddAnswer>;
  /** The refusal to start with, with `phase="failed"` (the tests and the harness). */
  refused?: string;
  /** The agenda that holds it, with `phase="held"` (the tests and the harness). */
  held?: AgendaHeld;
  /** The items the confirm offers beside a new one (`pickable`). */
  items?: readonly PickItem[];
  /** The phase to start in (`rest` on a page; the tests and the harness drive every state with it). */
  phase?: AddPhase;
  /** The choice to start with (a new item by default). */
  pick?: AgendaPick;
  /** The items it is on already, with `phase="added"`. */
  filed?: AgendaPartItem[];
  children: ReactNode;
}

interface AgendaScopeValue {
  project: string;
  phase: AddPhase;
  /** The server's sentence for the last add's 409; null for any other failure (the failed notice). */
  refused: string | null;
  /** The agenda that holds the piece, once a refused add learned another project's workspace filed it. */
  held: AgendaHeld | null;
  filed: AgendaPartItem[];
  items: readonly PickItem[];
  pick: AgendaPick;
  /** The held sentence `AgendaSlot` draws, where the confirm's close sends focus in `held`. */
  heldRef: RefObject<HTMLParagraphElement | null>;
  onPick: (pick: AgendaPick) => void;
  onAsk: () => void;
  onCancel: () => void;
  onSend: () => void;
}

const AgendaContext = createContext<AgendaScopeValue | null>(null);

export function AgendaScope({
  project,
  add,
  items = [],
  phase: initialPhase = "rest",
  pick: initialPick = NEW_ITEM,
  filed: initialFiled = [],
  refused: initialRefused,
  held: initialHeld,
  children,
}: AgendaScopeProps) {
  const [phase, setPhase] = useState<AddPhase>(initialPhase);
  const [refused, setRefused] = useState<string | null>(initialRefused ?? null);
  const [filed, setFiled] = useState<AgendaPartItem[]>(initialFiled);
  const [held, setHeld] = useState<AgendaHeld | null>(initialHeld ?? null);
  const [pick, setPick] = useState<AgendaPick>(initialPick);
  const heldRef = useRef<HTMLParagraphElement>(null);
  /** An answer lands only on the add that started it, and never after the page is left. */
  const ticket = useRef(0);
  const reread = useStateReread();
  useEffect(
    () => () => {
      ticket.current += 1;
    },
    [],
  );

  async function run() {
    const mine = ++ticket.current;
    let got: AddAnswer | null = null;
    try {
      got = add ? await add(pick) : null;
    } catch {
      got = null;
    }
    if (mine !== ticket.current) return;
    const settled = settle(got);
    if (settled.filed) setFiled(settled.filed);
    setHeld(settled.held);
    setRefused(settled.refused);
    setPhase((current) => answer(current, settled.ok));
    // the state line under the title follows, added or held alike (P142-5b)
    if (rereadsState(settled)) reread();
  }

  const value: AgendaScopeValue = {
    project,
    phase,
    refused,
    held,
    filed,
    items,
    pick,
    heldRef,
    onPick: (next) => {
      if (!isLocked(phase)) setPick(next);
    },
    onAsk: () => setPhase(ask),
    onCancel: () => setPhase(cancel),
    onSend: () => {
      if (send(phase) === phase) return;
      setPhase(send(phase));
      void run();
    },
  };
  return (
    <AgendaContext.Provider value={value}>{children}</AgendaContext.Provider>
  );
}

function useAgendaScope(): AgendaScopeValue {
  const value = useContext(AgendaContext);
  if (!value)
    throw new Error("AgendaHeadEnd and AgendaSlot need an AgendaScope");
  return value;
}

/** The head's end: the button and its confirm, then `Added to agenda`. */
export function AgendaHeadEnd() {
  const {
    project,
    phase,
    refused,
    items,
    pick,
    heldRef,
    onPick,
    onAsk,
    onCancel,
    onSend,
  } = useAgendaScope();
  const uid = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const statusRef = useRef<HTMLParagraphElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const title = ADD.title(project);
  const open = isOpen(phase);
  // the picked item stays in view in a long list when the confirm opens on it
  useEffect(() => {
    if (!open) return;
    listRef.current
      ?.querySelector<HTMLInputElement>("input:checked")
      ?.scrollIntoView({ block: "nearest" });
  }, [open]);
  const locked = isLocked(phase);

  if (phase === "added") return <AddedToAgenda statusRef={statusRef} />;
  // held elsewhere: no add, as a page opened on it now offers none (the Agenda part says which agenda holds it,
  // and the confirm's close sends focus to that sentence)
  if (phase === "held") return null;
  return (
    <div className="fi-send">
      <Button ref={buttonRef} variant="primary" onClick={onAsk}>
        {ADD.action}
      </Button>
      {isOpen(phase) ? (
        <Dialog
          label={title}
          onClose={onCancel}
          initialFocus={cancelRef}
          returnFocus={() =>
            focusBack<HTMLElement>(
              statusRef.current,
              buttonRef.current,
              heldRef.current,
            )
          }
          locked={locked}
        >
          <h2>{title}</h2>
          {phase === "failed" ? (
            <Notice danger role="alert">
              {refused ?? ADD.failed}
            </Notice>
          ) : null}
          <fieldset className="field fi-pick">
            <legend className="label">{PICK.legend}</legend>
            <div className="fi-pick-list" ref={listRef}>
              <label className="check fi-pick-option">
                <input
                  type="radio"
                  name={`${uid}-pick`}
                  checked={pick.kind === "new"}
                  disabled={locked}
                  onChange={() => onPick(NEW_ITEM)}
                />
                <span>{PICK.newItem}</span>
              </label>
              {items.map((item) => (
                <label key={item.id} className="check fi-pick-option">
                  <input
                    type="radio"
                    name={`${uid}-pick`}
                    checked={pick.kind === "item" && pick.id === item.id}
                    disabled={locked}
                    onChange={() => onPick({ kind: "item", id: item.id })}
                  />
                  <span className="fi-pick-item">
                    <span className="ws-id dim">{item.id}</span>
                    <span lang={item.lang}>{item.title}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <p>
            {pick.kind === "new"
              ? PICK.text.newItem
              : PICK.text.existing(pick.id)}
          </p>
          <DialogActions>
            <Button ref={cancelRef} disabled={locked} onClick={onCancel}>
              {ADD.cancel}
            </Button>
            <Button
              variant="primary"
              busy={locked}
              busyLabel={ADD.adding}
              onClick={onSend}
            >
              {ADD.action}
            </Button>
          </DialogActions>
        </Dialog>
      ) : null}
    </div>
  );
}

/**
 * The Agenda part's place: the items once added; the agenda that holds it once a refused add learned another
 * project's workspace filed it (the sentence a page opened on it now reads); nothing before.
 */
export function AgendaSlot() {
  const { filed, held, heldRef } = useAgendaScope();
  if (filed.length === 0 && held)
    return (
      <AgendaPart
        sentenceRef={heldRef}
        state={{
          kind: "not-offered",
          reason: "filed-elsewhere",
          text: notOfferedText({
            offered: false,
            reason: "filed-elsewhere",
            ...held,
          }),
        }}
      />
    );
  if (filed.length === 0) return null;
  return (
    <AgendaPart
      state={
        filed.some((i) => i.sync !== null)
          ? { kind: "waiting", items: filed }
          : { kind: "filed", items: filed }
      }
    />
  );
}
