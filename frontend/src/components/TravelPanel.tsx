import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { AlertOctagon, CheckCircle2, Plane, Scale, ShieldAlert } from 'lucide-react';
import {
  apiGet,
  apiPost,
  type FareComparisonResponse,
  type TravelItinerary,
  type TravelPolicy,
} from '../api/client';

interface TravelPanelProps {
  onRefreshOverview: () => void;
}

export default function TravelPanel({ onRefreshOverview }: TravelPanelProps) {
  const [policy, setPolicy] = useState<TravelPolicy | null>(null);
  const [itineraries, setItineraries] = useState<TravelItinerary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // New itinerary builder
  const [tripTitle, setTripTitle] = useState('');
  const [origin, setOrigin] = useState('JFK');
  const [destination, setDestination] = useState('SFO');
  const [flightCarrier, setFlightCarrier] = useState('Delta');
  const [cabinClass, setCabinClass] = useState('economy');
  const [flightCost, setFlightCost] = useState(540);
  const [hotelName, setHotelName] = useState('Palace Hotel SF');
  const [hotelNightly, setHotelNightly] = useState(320);

  // Disruption reporting
  const [disruptionTargetId, setDisruptionTargetId] = useState<string | null>(null);
  const [disruptionMsg, setDisruptionMsg] = useState('');

  // Fare comparator
  const [fareComparison, setFareComparison] = useState<FareComparisonResponse | null>(null);
  const [comparing, setComparing] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [pol, trips] = await Promise.all([
        apiGet<TravelPolicy>('/api/v1/travel/policy'),
        apiGet<TravelItinerary[]>('/api/v1/travel/itineraries'),
      ]);
      setPolicy(pol);
      setItineraries(trips);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load travel logistics.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleCreateItinerary(e: FormEvent) {
    e.preventDefault();
    if (!tripTitle.trim()) return;
    setError(null);
    setNotice(null);
    try {
      const dep = new Date(Date.now() + 10 * 86400_000);
      const ret = new Date(dep.getTime() + 2 * 86400_000);
      const created = await apiPost<TravelItinerary>('/api/v1/travel/itineraries', {
        traveler_name: 'Maya Lin',
        trip_title: tripTitle.trim(),
        origin: origin.trim().toUpperCase(),
        destination: destination.trim().toUpperCase(),
        departure_utc: dep.toISOString(),
        return_utc: ret.toISOString(),
        purpose: 'Executive business travel',
        segments: [
          {
            segment_type: 'flight',
            carrier: flightCarrier,
            reference: 'EXEC-101',
            origin: origin.trim().toUpperCase(),
            destination: destination.trim().toUpperCase(),
            depart_utc: dep.toISOString(),
            arrive_utc: new Date(dep.getTime() + 5 * 3600_000).toISOString(),
            cabin_class: cabinClass,
            cost_usd: flightCost,
          },
          {
            segment_type: 'hotel',
            carrier: hotelName,
            reference: 'HTL-202',
            origin: destination.trim().toUpperCase(),
            destination: destination.trim().toUpperCase(),
            depart_utc: new Date(dep.getTime() + 6 * 3600_000).toISOString(),
            arrive_utc: ret.toISOString(),
            nightly_rate_usd: hotelNightly,
            nights: 2,
            cost_usd: hotelNightly * 2,
          },
        ],
      });
      setTripTitle('');
      setNotice(
        created.policy_compliant
          ? `Created policy-compliant itinerary '${created.trip_title}'.`
          : `Created '${created.trip_title}' with ${created.policy_violations_json.length} policy warning(s).`
      );
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create itinerary.');
    }
  }

  async function handleSubmitApproval(itineraryId: string) {
    setError(null);
    setNotice(null);
    try {
      const updated = await apiPost<TravelItinerary>(
        `/api/v1/travel/itineraries/${itineraryId}/submit-approval`
      );
      setNotice(`Queued '${updated.trip_title}' for human booking approval.`);
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit booking approval.');
    }
  }

  async function handleReportDisruption(e: FormEvent, itineraryId: string) {
    e.preventDefault();
    if (!disruptionMsg.trim()) return;
    setError(null);
    try {
      const updated = await apiPost<TravelItinerary>(
        `/api/v1/travel/itineraries/${itineraryId}/disruptions`,
        {
          severity: 'warning',
          source: 'Airport Operations Feed',
          message: disruptionMsg.trim(),
        }
      );
      setDisruptionMsg('');
      setDisruptionTargetId(null);
      setNotice(`Logged disruption on '${updated.trip_title}' and generated contingency plan.`);
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to log disruption.');
    }
  }

  async function handleCompareFares() {
    setComparing(true);
    setError(null);
    try {
      const dep = new Date(Date.now() + 14 * 86400_000);
      const result = await apiPost<FareComparisonResponse>('/api/v1/travel/compare-fares', {
        origin: origin.trim().toUpperCase(),
        destination: destination.trim().toUpperCase(),
        departure_utc: dep.toISOString(),
        options: [
          {
            carrier: 'Delta',
            flight_number: 'DL 402',
            cabin_class: 'economy',
            price_usd: 495,
            stops: 0,
            refundable: false,
          },
          {
            carrier: 'United',
            flight_number: 'UA 815',
            cabin_class: 'premium_economy',
            price_usd: 890,
            stops: 0,
            refundable: true,
          },
          {
            carrier: 'JetBlue',
            flight_number: 'B6 912',
            cabin_class: 'first',
            price_usd: 2150,
            stops: 0,
            refundable: true,
          },
        ],
      });
      setFareComparison(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Fare comparison failed.');
    } finally {
      setComparing(false);
    }
  }

  if (loading && !policy) {
    return <div className="p-6 text-xs text-slate-500">Loading travel logistics workspace...</div>;
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          {notice}
        </div>
      )}

      {policy && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-slate-900">{policy.name}</h2>
              <p className="mt-1 text-xs text-slate-600">
                Flight Cap: <span className="font-semibold">${policy.max_flight_usd}</span> · Hotel
                Cap: <span className="font-semibold">${policy.max_hotel_nightly_usd}/night</span> ·
                Approval Required Above:{' '}
                <span className="font-semibold">${policy.require_approval_above_usd}</span> ·
                Advance Notice: <span className="font-semibold">{policy.advance_booking_days}d</span>
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {policy.allowed_cabin_classes_json.map((cabin) => (
                <span
                  key={cabin}
                  className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-700"
                >
                  {cabin}
                </span>
              ))}
            </div>
          </div>
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {itineraries.map((trip) => (
            <article
              key={trip.id}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Plane className="h-4 w-4 text-indigo-600" />
                    <h3 className="text-sm font-semibold text-slate-900">{trip.trip_title}</h3>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold uppercase text-slate-700">
                      {trip.status}
                    </span>
                    {trip.policy_compliant ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-medium text-emerald-800">
                        <CheckCircle2 className="h-3 w-3" /> Policy Compliant
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-0.5 text-[11px] font-medium text-rose-800">
                        <ShieldAlert className="h-3 w-3" /> Policy Exception
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-slate-600">
                    {trip.origin} → {trip.destination} · Traveler: {trip.traveler_name} · Est.{' '}
                    <span className="font-semibold">${trip.total_estimated_usd.toFixed(2)}</span>
                  </p>
                </div>

                <div className="flex flex-wrap gap-2">
                  {(trip.status === 'draft' || trip.status === 'disrupted') && (
                    <button
                      type="button"
                      onClick={() => void handleSubmitApproval(trip.id)}
                      className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
                    >
                      Submit for Booking Approval
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() =>
                      setDisruptionTargetId((cur) => (cur === trip.id ? null : trip.id))
                    }
                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Report Disruption
                  </button>
                </div>
              </div>

              {trip.policy_violations_json.length > 0 && (
                <ul className="mt-3 list-disc space-y-1 rounded-lg bg-rose-50 px-6 py-2.5 text-xs text-rose-800">
                  {trip.policy_violations_json.map((violation, i) => (
                    <li key={i}>{violation}</li>
                  ))}
                </ul>
              )}

              {trip.disruption_alerts_json.length > 0 && (
                <div className="mt-3 space-y-1.5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                  {trip.disruption_alerts_json.map((alert, idx) => (
                    <div key={idx} className="flex items-start gap-2">
                      <AlertOctagon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                      <div>
                        <span className="font-semibold">{alert.source}:</span> {alert.message}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <div className="mt-3 grid gap-2 sm:grid-cols-2">
                {trip.segments_json.map((seg, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs"
                  >
                    <div className="flex justify-between font-semibold text-slate-800">
                      <span>
                        [{seg.segment_type.toUpperCase()}] {seg.carrier} {seg.reference}
                      </span>
                      <span>${seg.cost_usd}</span>
                    </div>
                    <p className="mt-0.5 text-slate-600">
                      {seg.origin} → {seg.destination}
                      {seg.cabin_class ? ` · ${seg.cabin_class}` : ''}
                    </p>
                  </div>
                ))}
              </div>

              {trip.contingency_plan_json.length > 0 && (
                <div className="mt-3 border-t border-slate-100 pt-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    Disruption Contingency Plans
                  </p>
                  <div className="mt-1.5 space-y-1.5">
                    {trip.contingency_plan_json.map((plan, idx) => (
                      <div key={idx} className="rounded bg-slate-50 px-3 py-2 text-xs">
                        <span className="font-semibold text-slate-800">{plan.title}</span>
                        <span className="ml-2 text-slate-500">
                          (+${plan.estimated_extra_usd})
                        </span>
                        <p className="mt-0.5 text-slate-600">{plan.details}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {disruptionTargetId === trip.id && (
                <form
                  onSubmit={(e) => void handleReportDisruption(e, trip.id)}
                  className="mt-3 flex gap-2 border-t border-slate-100 pt-3"
                >
                  <input
                    type="text"
                    placeholder="Describe delay, cancellation, or weather advisory..."
                    value={disruptionMsg}
                    onChange={(e) => setDisruptionMsg(e.target.value)}
                    className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                    required
                  />
                  <button
                    type="submit"
                    className="rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-700"
                  >
                    Log Alert
                  </button>
                </form>
              )}
            </article>
          ))}
        </div>

        <div className="space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="text-sm font-semibold text-slate-900">Assemble New Itinerary</h3>
            <form onSubmit={(e) => void handleCreateItinerary(e)} className="mt-3 space-y-3">
              <input
                type="text"
                placeholder="Trip title (e.g. Chicago Partner Summit)"
                aria-label="Trip title"
                value={tripTitle}
                onChange={(e) => setTripTitle(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                required
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="text"
                  aria-label="Origin airport"
                  value={origin}
                  onChange={(e) => setOrigin(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  placeholder="JFK"
                />
                <input
                  type="text"
                  aria-label="Destination airport"
                  value={destination}
                  onChange={(e) => setDestination(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  placeholder="SFO"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="text"
                  aria-label="Flight carrier"
                  value={flightCarrier}
                  onChange={(e) => setFlightCarrier(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                />
                <select
                  aria-label="Cabin class"
                  value={cabinClass}
                  onChange={(e) => setCabinClass(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                >
                  <option value="economy">economy</option>
                  <option value="premium_economy">premium_economy</option>
                  <option value="business">business</option>
                  <option value="first">first</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label htmlFor="flight-cost" className="block text-[11px] text-slate-600">
                    Flight USD
                  </label>
                  <input
                    id="flight-cost"
                    type="number"
                    value={flightCost}
                    onChange={(e) => setFlightCost(Number(e.target.value))}
                    className="mt-0.5 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label htmlFor="hotel-nightly" className="block text-[11px] text-slate-600">
                    Hotel $/night
                  </label>
                  <input
                    id="hotel-nightly"
                    type="number"
                    value={hotelNightly}
                    onChange={(e) => setHotelNightly(Number(e.target.value))}
                    className="mt-0.5 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                  />
                </div>
              </div>
              <input
                type="text"
                aria-label="Hotel property"
                value={hotelName}
                onChange={(e) => setHotelName(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
              <button
                type="submit"
                className="w-full rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Check Policy &amp; Save Draft
              </button>
            </form>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Scale className="h-4 w-4 text-indigo-600" />
                <h3 className="text-sm font-semibold text-slate-900">Policy Fare Comparator</h3>
              </div>
              <button
                type="button"
                disabled={comparing}
                onClick={() => void handleCompareFares()}
                className="rounded-lg bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
              >
                {comparing ? 'Comparing...' : 'Compare Fares'}
              </button>
            </div>
            {fareComparison && (
              <div className="mt-3 space-y-2 text-xs">
                {fareComparison.results.map((fare) => (
                  <div
                    key={fare.flight_number}
                    className={`rounded-lg border p-2.5 ${
                      fare.recommended
                        ? 'border-emerald-300 bg-emerald-50'
                        : fare.policy_compliant
                        ? 'border-slate-200 bg-slate-50'
                        : 'border-rose-200 bg-rose-50'
                    }`}
                  >
                    <div className="flex justify-between font-semibold">
                      <span>
                        {fare.carrier} {fare.flight_number} ({fare.cabin_class})
                      </span>
                      <span>${fare.price_usd}</span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-600">
                      {fare.recommended ? 'Recommended · ' : ''}
                      Saves ${fare.savings_vs_highest_usd} vs highest quote
                    </p>
                    {fare.violations.length > 0 && (
                      <p className="mt-0.5 text-[11px] text-rose-700">{fare.violations.join(' ')}</p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
