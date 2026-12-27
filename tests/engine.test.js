// RoutePilot engine tests. Author: Aryanmouli Cherupalli.
const test = require('node:test');
const assert = require('node:assert');
const { blankState, handle } = require('../lib/engine');

const NOW = new Date('2027-03-01T09:00:00Z');
const run = (state, command) => handle(state, command, { now: NOW });
const withTrip = () => {
  const state = blankState();
  run(state, 'plan trip to Lisbon from 2027-03-10 to 2027-03-14 budget 1200');
  return state;
};

test('trip saved with documents', () => {
  const state = withTrip();
  assert.strictEqual(state.trips.length, 1);
  assert.strictEqual(state.documents.length, 6);
});

test('duplicate trip refused', () => {
  const state = withTrip();
  const reply = run(state, 'plan trip to Lisbon from 2027-03-10 to 2027-03-14').reply;
  assert.ok(reply.includes('already saved'));
  assert.strictEqual(state.trips.length, 1);
});

test('end before start refused', () => {
  const state = blankState();
  assert.strictEqual(
    run(state, 'plan trip to Lisbon from 2027-03-14 to 2027-03-10').verified, false);
});

test('countdown', () => {
  assert.ok(run(withTrip(), 'countdown').reply.includes('starts in 9 days'));
});

test('itinerary clash warned', () => {
  const state = withTrip();
  run(state, 'on 2027-03-11 at 10:00 visit the museum');
  assert.ok(run(state, 'on 2027-03-11 at 10:00 boat tour').reply.includes('clash'));
});

test('packing beach scaled', () => {
  const state = withTrip();
  run(state, 'packing list for a beach trip 5 days');
  const items = state.packing.map((p) => p.item);
  assert.ok(items.includes('swimsuit') && items.includes('5 tops'));
});

test('document done', () => {
  assert.ok(run(withTrip(), 'document done passport').reply
    .includes('5 document item(s) still open'));
});

test('expense budget left', () => {
  assert.ok(run(withTrip(), 'spent 80 on hotel').reply
    .includes('Budget left: 1,120.00'));
});

test('currency user rate', () => {
  assert.ok(run(blankState(), 'convert 100 USD to EUR at rate 0.92').reply
    .includes('92.00 EUR'));
});

test('time convert next day', () => {
  const reply = run(blankState(), 'convert 22:00 from UTC-5 to UTC+1').reply;
  assert.ok(reply.includes('04:00') && reply.includes('next day'));
});

test('flight time', () => {
  assert.ok(run(blankState(), 'flight time 3500 miles at 500 mph').reply
    .includes('7 hour(s) 0 minute(s)'));
});

test('delete trips needs approval', () => {
  const state = withTrip();
  run(state, 'delete all trips');
  assert.strictEqual(state.trips.length, 1);
  run(state, 'approve 1');
  assert.strictEqual(state.trips.length, 0);
});

test('memory and briefing', () => {
  const state = withTrip();
  run(state, 'remember home airport is EWR');
  assert.ok(run(state, 'briefing').reply.includes('Lisbon'));
});

test('demo mode honest', () => {
  const result = run(blankState(), 'best hotel in Lisbon');
  assert.strictEqual(result.tool, 'demo');
  assert.strictEqual(result.verified, false);
});
