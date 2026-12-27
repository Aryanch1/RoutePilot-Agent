// RoutePilot Agent engine (mobile and web). Author: Aryanmouli Cherupalli.
// MIT License. Mirrors desktop/agent.py: trips with dates and budgets,
// itinerary with clash warnings, packing lists, documents checklist,
// trip spending, timezone and currency maths with your own rates,
// flight time maths, memory, approval inbox, reminders, follow ups,
// daily briefing. Gemini governs general questions when a key is
// present; otherwise the app says plainly it is in offline demo mode.
// RoutePilot never books, buys, or sends anything.

const APPROVAL_EXPIRY_HOURS = 48;

const HELP_TEXT = `RoutePilot commands, in plain words:
Trips: plan trip to Lisbon from 2027-03-10 to 2027-03-14 budget 1200 | trips | next trip | countdown
Itinerary: on 2027-03-11 at 10:00 visit the museum | itinerary
Packing: packing list for a beach trip 5 days | pack passport | packed passport | packing
Documents: documents | document done passport
Money: spent 80 on hotel | trip budget | convert 100 USD to EUR at rate 0.92
Time: time difference between UTC+1 and UTC-5 | convert 09:00 from UTC-5 to UTC+1 | flight time 3500 miles at 500 mph
Memory: remember home airport is EWR | what do you remember | forget everything
Approvals: approvals | approve 1 | reject 1 | snooze approval 1 | delete all trips
Reminders: remind me tomorrow to check in online | reminders | done reminder 1
Follow ups: follow up on visa appointment | follow ups | resolve follow up 1
Also: briefing | voice | help
RoutePilot never books, buys, or sends anything.`;

const PACKING_KINDS = {
  beach: ['swimsuit', 'sunscreen', 'sandals', 'sunglasses', 'beach towel', 'dry bag'],
  cold: ['heavy coat', 'gloves', 'warm hat', 'thermal layers', 'waterproof boots', 'lip balm'],
  business: ['blazer', 'dress shoes', 'laptop', 'laptop charger', 'presentation notes', 'wrinkle spray'],
  hiking: ['hiking boots', 'rain jacket', 'water bottle', 'trail snacks', 'headlamp', 'first aid kit'],
  city: ['comfortable walking shoes', 'small day bag', 'umbrella', 'power bank', 'city map notes'],
};
const PACKING_BASE = ['passport or ID', 'phone charger', 'toothbrush', 'medicines', 'wallet', 'headphones'];
const DEFAULT_DOCUMENTS = ['passport or ID', 'booking confirmations', 'travel insurance details',
  'payment card', 'emergency contacts', 'copies of documents'];

function blankState() {
  return {
    preferences: {}, trips: [], itinerary: [], packing: [], documents: [],
    expenses: [], approvals: [], reminders: [], followUps: [],
    counters: { trip: 0, item: 0, expense: 0, approval: 0, reminder: 0, followUp: 0 },
  };
}

const money = (v) => Number(v).toLocaleString('en-US',
  { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const parseDay = (s) => {
  const d = new Date(`${s}T00:00:00Z`);
  return Number.isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== s ? null : d;
};
const dayMs = 86400000;

function nextTrip(state, today) {
  const upcoming = state.trips
    .filter((t) => parseDay(t.end) >= today)
    .sort((a, b) => a.start.localeCompare(b.start));
  return upcoming[0] || null;
}

function addApproval(state, kind, title, risk, consequence, now) {
  state.counters.approval += 1;
  const approval = {
    id: state.counters.approval, kind, title, risk, consequence,
    status: 'pending', createdAt: now.toISOString(), snoozedUntil: null, note: '',
  };
  state.approvals.push(approval);
  return approval;
}

const approvalReply = (a) =>
  `Approval needed (#${a.id}, risk: ${a.risk}): ${a.title}. ${a.consequence} ` +
  `Say approve ${a.id}, reject ${a.id}, or snooze approval ${a.id}. ` +
  `It expires in ${APPROVAL_EXPIRY_HOURS} hours if you do nothing.`;

function briefing(state, now) {
  const today = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  const lines = [`Travel briefing for ${today.toISOString().slice(0, 10)}.`];
  const trip = nextTrip(state, today);
  if (trip) {
    const days = Math.round((parseDay(trip.start) - today) / dayMs);
    const when = days === 0 ? 'starts today' : days < 0 ? 'is under way'
      : `starts in ${days} day${days !== 1 ? 's' : ''}`;
    lines.push(`Next trip: ${trip.destination} ${trip.start} to ${trip.end} (${when}).`);
    const spent = state.expenses.filter((e) => e.tripId === trip.id)
      .reduce((sum, e) => sum + e.amount, 0);
    if (trip.budget) {
      lines.push(`Trip budget ${money(trip.budget)}, spent ${money(spent)}, left ${money(trip.budget - spent)}.`);
    }
    const unpacked = state.packing.filter((p) => p.tripId === trip.id && !p.packed);
    if (unpacked.length) lines.push(`Still to pack: ${unpacked.length} item(s).`);
    const openDocs = state.documents.filter((d) => d.tripId === trip.id && !d.done);
    if (openDocs.length) lines.push(`Documents still open: ${openDocs.length}.`);
  } else {
    lines.push('No upcoming trip saved. Say: plan trip to Lisbon from 2027-03-10 to 2027-03-14 budget 1200.');
  }
  const due = state.reminders.filter((r) => !r.done && parseDay(r.due) <= today);
  if (due.length) lines.push(`Reminders due: ${due.map((r) => r.title).join('; ')}.`);
  const openFollow = state.followUps.filter((f) => !f.done);
  if (openFollow.length) lines.push(`Open follow ups: ${openFollow.map((f) => f.title).join('; ')}.`);
  const pending = state.approvals.filter((a) => a.status === 'pending');
  if (pending.length) lines.push(`${pending.length} approval(s) waiting. Say approvals.`);
  return lines.join('\n');
}

function handle(state, command, options = {}) {
  const now = options.now ? new Date(options.now) : new Date();
  const today = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  for (const a of state.approvals) {
    if (a.status === 'pending'
      && now - new Date(a.createdAt) > APPROVAL_EXPIRY_HOURS * 3600000) {
      a.status = 'expired';
    }
  }
  const text = String(command).trim().split(/\s+/).join(' ');
  const low = text.toLowerCase();
  const result = (tool, plan, reply, verified = true, mode = 'demo') =>
    ({ state, tool, plan, reply, verified, mode });
  let m;

  if (!text || low === 'help' || low === 'commands') {
    return result('help', 'show commands', HELP_TEXT);
  }
  if (low === 'voice') {
    return result('voice', 'voice fallback',
      'Use the voice button where the browser speech tools exist; typed input always works as the fallback.');
  }

  m = text.match(/^remember (.+?) is (.+)$/i);
  if (m) {
    const key = m[1].trim().toLowerCase();
    state.preferences[key] = m[2].trim();
    return result('memory', `remember ${key}`,
      `Remembered: ${key} is ${state.preferences[key]}.`,
      state.preferences[key] === m[2].trim());
  }
  if (['what do you remember', 'memory', 'preferences'].includes(low)) {
    const keys = Object.keys(state.preferences).sort();
    if (!keys.length) {
      return result('memory', 'show memory',
        'Nothing remembered yet. Say: remember home airport is EWR.');
    }
    return result('memory', 'show memory',
      'What I remember:\n' + keys.map((k) => `${k}: ${state.preferences[k]}`).join('\n'));
  }
  if (low === 'forget everything' || low === 'clear memory') {
    const a = addApproval(state, 'clear-memory',
      'Clear all remembered preferences', 'medium',
      'Every remembered preference is deleted. Trips stay.', now);
    return result('approval', 'request approval to clear memory', approvalReply(a));
  }

  m = text.match(/^(?:plan|add) trip to (.+?) from (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})(?: budget ([\d,]+(?:\.\d+)?))?$/i);
  if (m) {
    const destination = m[1].trim();
    const start = parseDay(m[2]);
    const end = parseDay(m[3]);
    if (!start || !end) {
      return result('trip', 'validate dates',
        'Those dates do not look real. Use YYYY-MM-DD.', false);
    }
    if (end < start) {
      return result('trip', 'validate dates',
        'The end date is before the start date, so I saved nothing. Check the dates and try again.', false);
    }
    if (state.trips.some((t) => t.destination.toLowerCase() === destination.toLowerCase()
      && t.start === m[2])) {
      return result('trip', 'check duplicate',
        `A trip to ${destination} starting ${m[2]} is already saved, so I did not add a duplicate.`);
    }
    const budget = m[4] ? parseFloat(m[4].replace(/,/g, '')) : 0;
    state.counters.trip += 1;
    const trip = { id: state.counters.trip, destination, start: m[2], end: m[3], budget };
    state.trips.push(trip);
    for (const doc of DEFAULT_DOCUMENTS) {
      state.counters.item += 1;
      state.documents.push({ id: state.counters.item, tripId: trip.id, item: doc, done: false });
    }
    const nights = Math.round((end - start) / dayMs);
    let reply = `Trip saved: ${destination}, ${trip.start} to ${trip.end} (${nights} night${nights !== 1 ? 's' : ''})`;
    if (budget) reply += `, budget ${money(budget)}`;
    reply += '. A documents checklist is ready; say documents. Nothing was booked.';
    return result('trip', `save trip to ${destination}`, reply,
      state.trips.some((t) => t.id === trip.id));
  }
  if (['trips', 'my trips', 'list trips'].includes(low)) {
    if (!state.trips.length) {
      return result('trip', 'list trips',
        'No trips saved yet. Say: plan trip to Lisbon from 2027-03-10 to 2027-03-14 budget 1200.');
    }
    return result('trip', 'list trips', [...state.trips]
      .sort((a, b) => a.start.localeCompare(b.start))
      .map((t) => `${t.destination}: ${t.start} to ${t.end}`
        + (t.budget ? `, budget ${money(t.budget)}` : '')).join('\n'));
  }
  if (low === 'next trip' || low === 'countdown') {
    const trip = nextTrip(state, today);
    if (!trip) return result('trip', 'find next trip', 'No upcoming trip saved yet.');
    const days = Math.round((parseDay(trip.start) - today) / dayMs);
    const when = days === 0 ? 'starts today' : days < 0 ? 'is under way'
      : `starts in ${days} day${days !== 1 ? 's' : ''}`;
    return result('trip', 'countdown',
      `Next trip: ${trip.destination} ${when} (${trip.start} to ${trip.end}).`);
  }
  if (low === 'delete all trips') {
    if (!state.trips.length) {
      return result('approval', 'check trips', 'There are no trips to delete.');
    }
    const a = addApproval(state, 'delete-trips',
      `Delete all ${state.trips.length} trip(s)`, 'high',
      'Every trip, itinerary item, packing item, document and trip expense is deleted. This cannot be undone.', now);
    return result('approval', 'request approval to delete trips', approvalReply(a));
  }

  m = text.match(/^on (\d{4}-\d{2}-\d{2})(?: at (\d{1,2}:\d{2}))? (.+)$/i);
  if (m && parseDay(m[1])) {
    const trip = nextTrip(state, today);
    if (!trip) {
      return result('itinerary', 'find trip',
        'Save a trip first, then add itinerary items.', false);
    }
    const [, day, at = '', titleRaw] = m;
    const title = titleRaw.trim();
    const clash = state.itinerary.filter((i) => i.tripId === trip.id
      && i.day === day && at && i.time === at);
    state.counters.item += 1;
    state.itinerary.push({ id: state.counters.item, tripId: trip.id, day, time: at, title });
    let reply = `Added to ${trip.destination} itinerary: ${day}${at ? ` ${at}` : ''} ${title}.`;
    if (clash.length) {
      reply += ` Warning: ${clash[0].title} is already at that time, so the two clash.`;
    }
    return result('itinerary', 'add itinerary item', reply,
      state.itinerary.some((i) => i.title === title && i.day === day));
  }
  if (low === 'itinerary' || low === 'show itinerary') {
    const trip = nextTrip(state, today);
    if (!trip) return result('itinerary', 'show itinerary', 'No upcoming trip saved yet.');
    const items = state.itinerary.filter((i) => i.tripId === trip.id)
      .sort((a, b) => `${a.day}${a.time}`.localeCompare(`${b.day}${b.time}`));
    if (!items.length) {
      return result('itinerary', 'show itinerary',
        `No itinerary items yet for ${trip.destination}. Say: on 2027-03-11 at 10:00 visit the museum.`);
    }
    const lines = [`${trip.destination} itinerary:`];
    let current = null;
    for (const item of items) {
      if (item.day !== current) { current = item.day; lines.push(current); }
      lines.push(`  ${item.time || '--:--'} ${item.title}`);
    }
    return result('itinerary', 'show itinerary', lines.join('\n'));
  }

  m = low.match(/^packing list for (?:a |an )?(\w+) trip (\d+) days?$/);
  if (m) {
    const kind = m[1];
    const days = parseInt(m[2], 10);
    if (!PACKING_KINDS[kind]) {
      return result('packing', 'check kind',
        `I know these packing kinds: ${Object.keys(PACKING_KINDS).sort().join(', ')}.`, false);
    }
    const trip = nextTrip(state, today);
    const tripId = trip ? trip.id : 0;
    const items = [...PACKING_BASE, ...PACKING_KINDS[kind],
      `${Math.min(days, 7)} tops`, `${Math.min(days, 7)} sets of underwear`,
      `${Math.max(1, Math.ceil(days / 2))} bottoms`];
    const existing = new Set(state.packing.filter((p) => p.tripId === tripId)
      .map((p) => p.item.toLowerCase()));
    let added = 0;
    for (const item of items) {
      if (existing.has(item.toLowerCase())) continue;
      state.counters.item += 1;
      state.packing.push({ id: state.counters.item, tripId, item, packed: false });
      added += 1;
    }
    return result('packing', `build ${kind} packing list`,
      `${kind[0].toUpperCase()}${kind.slice(1)} packing list for ${days} day(s) ready: ${added} new item(s) added`
      + (trip ? ` for ${trip.destination}` : '')
      + '. Say packing to see it, and packed <item> as you pack.',
      added === items.filter((i) => !existing.has(i.toLowerCase())).length);
  }
  m = text.match(/^pack (.+)$/i);
  if (m && !low.startsWith('packing')) {
    const item = m[1].trim();
    const trip = nextTrip(state, today);
    const tripId = trip ? trip.id : 0;
    if (state.packing.some((p) => p.tripId === tripId
      && p.item.toLowerCase() === item.toLowerCase())) {
      return result('packing', 'check duplicate',
        `${item} is already on the packing list.`);
    }
    state.counters.item += 1;
    state.packing.push({ id: state.counters.item, tripId, item, packed: false });
    return result('packing', 'add packing item', `Added to packing list: ${item}.`);
  }
  m = text.match(/^packed (.+)$/i);
  if (m) {
    const item = m[1].trim().toLowerCase();
    const entry = state.packing.find((p) => p.item.toLowerCase().includes(item));
    if (!entry) return result('packing', 'find item', 'That item is not on the packing list.', false);
    entry.packed = true;
    const left = state.packing.filter((p) => !p.packed).length;
    return result('packing', 'mark packed',
      `Packed: ${entry.item}. ${left} item(s) still to pack.`, entry.packed);
  }
  if (low === 'packing' || low === 'packing list') {
    if (!state.packing.length) {
      return result('packing', 'show packing',
        'No packing list yet. Say: packing list for a beach trip 5 days.');
    }
    const done = state.packing.filter((p) => p.packed).length;
    return result('packing', 'show packing',
      `Packing (${done} of ${state.packing.length} packed):\n`
      + state.packing.map((p) => `${p.packed ? 'x ' : '- '}${p.item}`).join('\n'));
  }

  m = text.match(/^document done (.+)$/i);
  if (m) {
    const item = m[1].trim().toLowerCase();
    const entry = state.documents.find((d) => d.item.toLowerCase().includes(item));
    if (!entry) {
      return result('documents', 'find document',
        'That item is not on the documents checklist.', false);
    }
    entry.done = true;
    const left = state.documents.filter((d) => !d.done).length;
    return result('documents', 'mark document done',
      `Done: ${entry.item}. ${left} document item(s) still open.`, entry.done);
  }
  if (low === 'documents' || low === 'documents checklist') {
    if (!state.documents.length) {
      return result('documents', 'show documents',
        'No documents checklist yet. Save a trip first and one is created for you.');
    }
    return result('documents', 'show documents',
      'Documents checklist:\n'
      + state.documents.map((d) => `${d.done ? 'x ' : '- '}${d.item}`).join('\n')
      + '\nSay document done <item> as you sort each one. Check official sources for visa and entry rules; I never guess those.');
  }

  m = text.match(/^spent ([\d,]+(?:\.\d+)?) on (.+)$/i);
  if (m) {
    const trip = nextTrip(state, today);
    if (!trip) {
      return result('expense', 'find trip',
        'Save a trip first, then log trip spending.', false);
    }
    const amount = parseFloat(m[1].replace(/,/g, ''));
    const label = m[2].trim();
    state.counters.expense += 1;
    state.expenses.push({ id: state.counters.expense, tripId: trip.id, amount, label });
    const spent = state.expenses.filter((e) => e.tripId === trip.id)
      .reduce((sum, e) => sum + e.amount, 0);
    let reply = `Logged ${money(amount)} on ${label} for ${trip.destination}. Trip spending so far: ${money(spent)}.`;
    if (trip.budget) {
      const left = trip.budget - spent;
      reply += left >= 0 ? ` Budget left: ${money(left)}.`
        : ` That is ${money(-left)} over budget.`;
    }
    return result('expense', 'log trip expense', reply,
      state.expenses.some((e) => e.label === label && e.amount === amount));
  }
  if (low === 'trip budget' || low === 'budget') {
    const trip = nextTrip(state, today);
    if (!trip) return result('expense', 'trip budget', 'No upcoming trip saved yet.');
    const spent = state.expenses.filter((e) => e.tripId === trip.id)
      .reduce((sum, e) => sum + e.amount, 0);
    if (!trip.budget) {
      return result('expense', 'trip budget',
        `${trip.destination}: spent ${money(spent)} so far. No budget was set for this trip.`);
    }
    const nights = Math.max(1, Math.round((parseDay(trip.end) - parseDay(trip.start)) / dayMs));
    const left = trip.budget - spent;
    return result('expense', 'trip budget',
      `${trip.destination} budget ${money(trip.budget)}, spent ${money(spent)}, left ${money(left)} (${money(left / nights)} per night over ${nights} night(s)).`);
  }
  m = text.match(/^convert ([\d,]+(?:\.\d+)?) ([A-Za-z]{3}) to ([A-Za-z]{3}) at rate ([\d.]+)$/i);
  if (m) {
    const amount = parseFloat(m[1].replace(/,/g, ''));
    const rate = parseFloat(m[4]);
    return result('currency', 'convert with your rate',
      `${money(amount)} ${m[2].toUpperCase()} at your rate ${rate} is ${money(amount * rate)} ${m[3].toUpperCase()}. I use only the rate you give me, never a guessed live rate.`);
  }

  const offset = (v) => {
    const sign = v[0] === '+' ? 1 : -1;
    const [h, min = '0'] = v.slice(1).split(':');
    return sign * (parseInt(h, 10) * 60 + parseInt(min, 10));
  };
  m = low.match(/^time difference between utc([+-]\d{1,2}(?::\d{2})?) and utc([+-]\d{1,2}(?::\d{2})?)$/);
  if (m) {
    const diff = Math.abs(offset(m[1]) - offset(m[2]));
    return result('timezone', 'time difference',
      `The difference is ${Math.floor(diff / 60)} hour(s) ${diff % 60} minute(s).`);
  }
  m = low.match(/^convert (\d{1,2}):(\d{2}) from utc([+-]\d{1,2}(?::\d{2})?) to utc([+-]\d{1,2}(?::\d{2})?)$/);
  if (m) {
    const start = parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
    let shifted = start - offset(m[3]) + offset(m[4]);
    let dayNote = '';
    if (shifted >= 1440) dayNote = ' the next day';
    else if (shifted < 0) dayNote = ' the previous day';
    shifted = ((shifted % 1440) + 1440) % 1440;
    const pad = (n) => String(n).padStart(2, '0');
    return result('timezone', 'convert time',
      `${pad(parseInt(m[1], 10))}:${m[2]} at UTC${m[3]} is ${pad(Math.floor(shifted / 60))}:${pad(shifted % 60)} at UTC${m[4]}${dayNote}.`);
  }
  m = low.match(/^flight time ([\d,]+(?:\.\d+)?) miles at ([\d,]+(?:\.\d+)?) mph$/);
  if (m) {
    const miles = parseFloat(m[1].replace(/,/g, ''));
    const speed = parseFloat(m[2].replace(/,/g, ''));
    if (speed <= 0) return result('flight', 'flight time', 'Speed must be above zero.', false);
    const hours = miles / speed;
    let whole = Math.floor(hours);
    let minutes = Math.round((hours - whole) * 60);
    if (minutes === 60) { whole += 1; minutes = 0; }
    return result('flight', 'flight time',
      `${money(miles)} miles at ${money(speed)} mph is about ${whole} hour(s) ${minutes} minute(s) in the air, before taxi, climb, descent and wind.`);
  }

  if (low === 'approvals') {
    const pending = state.approvals.filter((a) => a.status === 'pending');
    if (!pending.length) return result('approval', 'list approvals', 'No approvals waiting.');
    return result('approval', 'list approvals',
      pending.map((a) => `#${a.id} [${a.risk}] ${a.title} - ${a.consequence}`).join('\n'));
  }
  m = low.match(/^(approve|reject) (\d+)$/);
  if (m) {
    const approval = state.approvals.find((a) => a.id === parseInt(m[2], 10));
    if (!approval || approval.status !== 'pending') {
      return result('approval', 'find approval', 'No pending approval with that number.', false);
    }
    if (m[1] === 'reject') {
      approval.status = 'rejected';
      return result('approval', 'reject',
        `Rejected: ${approval.title}. Nothing changed.`, approval.status === 'rejected');
    }
    approval.status = 'approved';
    if (approval.kind === 'delete-trips') {
      const count = state.trips.length;
      state.trips = []; state.itinerary = []; state.packing = [];
      state.documents = []; state.expenses = [];
      return result('approval', 'delete trips',
        `Approved and done: ${count} trip(s) and their items deleted, verified empty.`,
        state.trips.length === 0);
    }
    if (approval.kind === 'clear-memory') {
      state.preferences = {};
      return result('approval', 'clear memory',
        'Approved and done: remembered preferences cleared, verified empty.',
        Object.keys(state.preferences).length === 0);
    }
    return result('approval', 'approve', `Approved: ${approval.title}.`);
  }
  m = low.match(/^snooze approval (\d+)$/);
  if (m) {
    const approval = state.approvals.find((a) => a.id === parseInt(m[1], 10));
    if (!approval || approval.status !== 'pending') {
      return result('approval', 'find approval', 'No pending approval with that number.', false);
    }
    approval.snoozedUntil = new Date(now.getTime() + 24 * 3600000).toISOString();
    approval.createdAt = now.toISOString();
    return result('approval', 'snooze approval',
      `Snoozed approval #${approval.id} for 24 hours. It stays pending and nothing has changed.`);
  }
  m = text.match(/^edit approval (\d+) (.+)$/i);
  if (m) {
    const approval = state.approvals.find((a) => a.id === parseInt(m[1], 10));
    if (!approval || approval.status !== 'pending') {
      return result('approval', 'find approval', 'No pending approval with that number.', false);
    }
    approval.note = m[2].trim();
    return result('approval', 'edit approval note',
      `Note saved on approval #${approval.id}: ${approval.note}. It is still pending your yes.`);
  }

  m = text.match(/^remind me (tomorrow|today) to (.+)$/i);
  if (m) {
    const due = new Date(today.getTime()
      + (m[1].toLowerCase() === 'tomorrow' ? dayMs : 0));
    const title = m[2].trim();
    state.counters.reminder += 1;
    state.reminders.push({
      id: state.counters.reminder, title,
      due: due.toISOString().slice(0, 10), done: false,
    });
    return result('reminder', 'add reminder',
      `Reminder set for ${due.toISOString().slice(0, 10)}: ${title}.`);
  }
  if (low === 'reminders') {
    const open = state.reminders.filter((r) => !r.done);
    if (!open.length) return result('reminder', 'list reminders', 'No open reminders.');
    return result('reminder', 'list reminders',
      open.map((r) => `#${r.id} ${r.due} ${r.title}`).join('\n'));
  }
  m = low.match(/^done reminder (\d+)$/);
  if (m) {
    const item = state.reminders.find((r) => r.id === parseInt(m[1], 10));
    if (!item) return result('reminder', 'find reminder', 'No reminder with that number.', false);
    item.done = true;
    return result('reminder', 'complete reminder', `Done: ${item.title}.`, item.done);
  }

  m = text.match(/^follow up on (.+)$/i);
  if (m) {
    const title = m[1].trim();
    state.counters.followUp += 1;
    state.followUps.push({
      id: state.counters.followUp, title, done: false,
      createdAt: now.toISOString(),
    });
    return result('followup', 'add follow up',
      `Follow up saved: ${title}. It stays open until you resolve it.`);
  }
  if (low === 'follow ups' || low === 'followups') {
    const open = state.followUps.filter((f) => !f.done);
    if (!open.length) return result('followup', 'list follow ups', 'No open follow ups.');
    return result('followup', 'list follow ups',
      open.map((f) => `#${f.id} ${f.title}`).join('\n'));
  }
  m = low.match(/^resolve follow up (\d+)$/);
  if (m) {
    const item = state.followUps.find((f) => f.id === parseInt(m[1], 10));
    if (!item) return result('followup', 'find follow up', 'No follow up with that number.', false);
    item.done = true;
    return result('followup', 'resolve follow up', `Resolved: ${item.title}.`, item.done);
  }

  if (low === 'briefing' || low === 'daily briefing') {
    return result('briefing', 'daily travel briefing', briefing(state, now));
  }

  if (options.geminiAnswer) {
    return result('gemini', 'ask Gemini', options.geminiAnswer, true, 'live');
  }
  return result('demo', 'offline demo fallback',
    'Offline demo mode: no working Gemini key, so I cannot answer general questions or invent travel facts. Every local tool still works. Type help to see them, or add your Gemini key for live answers.',
    false);
}

module.exports = { blankState, handle, briefing };
