export interface RouteApproval {
  id: number; kind: string; title: string; risk: string;
  consequence: string; status: string; createdAt: string;
  snoozedUntil: string | null; note: string;
}
export interface RouteTrip {
  id: number; destination: string; start: string; end: string; budget: number;
}
export interface RouteItineraryItem {
  id: number; tripId: number; day: string; time: string; title: string;
}
export interface RoutePackingItem {
  id: number; tripId: number; item: string; packed: boolean;
}
export interface RouteDocument { id: number; tripId: number; item: string; done: boolean }
export interface RouteExpense { id: number; tripId: number; amount: number; label: string }
export interface RouteReminder { id: number; title: string; due: string; done: boolean }
export interface RouteFollowUp { id: number; title: string; done: boolean; createdAt: string }
export interface RouteState {
  preferences: Record<string, string>;
  trips: RouteTrip[];
  itinerary: RouteItineraryItem[];
  packing: RoutePackingItem[];
  documents: RouteDocument[];
  expenses: RouteExpense[];
  approvals: RouteApproval[];
  reminders: RouteReminder[];
  followUps: RouteFollowUp[];
  counters: { trip: number; item: number; expense: number; approval: number; reminder: number; followUp: number };
}
export interface RouteResult {
  state: RouteState; tool: string; plan: string; reply: string;
  verified: boolean; mode: string;
}
export function blankState(): RouteState;
export function handle(
  state: RouteState,
  command: string,
  options?: { now?: Date | string; geminiAnswer?: string; mode?: string }
): RouteResult;
export function briefing(state: RouteState, now: Date): string;
