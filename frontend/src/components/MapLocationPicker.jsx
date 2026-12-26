import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { AlertTriangle, Bug, Check, Crosshair, Loader2, MapPin, Search, X } from 'lucide-react';

const IS_DEV = Boolean(import.meta.env.DEV);

const pinIcon = L.divIcon({
  className: 'twiggy-map-pin',
  html: `<div style="width:28px;height:28px;background:#143B2A;border:3px solid #A3E635;border-radius:9999px 9999px 9999px 0;transform:rotate(-45deg);box-shadow:0 4px 12px rgba(0,0,0,0.3);"></div>`,
  iconSize: [28, 28],
  iconAnchor: [14, 28],
});

// Neutral India overview ONLY when no real coordinates exist yet — never claimed as user location
const NEUTRAL_CENTER = [20.5937, 78.9629];

export default function MapLocationPicker({
  open,
  initialLat = null,
  initialLng = null,
  initialAddress = '',
  initialCity = '',
  savedDbLocation = null,
  onClose,
  onConfirm,
}) {
  const mapElRef = useRef(null);
  const mapRef = useRef(null);
  const markerRef = useRef(null);
  const geoReqIdRef = useRef(0);
  const geoAbortRef = useRef(null);

  const hasInitCoords = initialLat != null && initialLng != null && Number.isFinite(Number(initialLat)) && Number.isFinite(Number(initialLng));

  const [lat, setLat] = useState(hasInitCoords ? Number(initialLat) : null);
  const [lng, setLng] = useState(hasInitCoords ? Number(initialLng) : null);
  const [accuracy, setAccuracy] = useState(null);
  const [gpsTimestamp, setGpsTimestamp] = useState(null);
  const [rawGps, setRawGps] = useState(null);
  const [rawReverse, setRawReverse] = useState(null);
  const [showDebug, setShowDebug] = useState(false);

  const [address, setAddress] = useState(initialAddress || '');
  const [city, setCity] = useState(initialCity || '');
  const [stateName, setStateName] = useState('');
  const [postalCode, setPostalCode] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [locating, setLocating] = useState(false);
  const [geoLoading, setGeoLoading] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  const reverseGeocode = async (newLat, newLng) => {
    // Cancel any earlier in-flight reverse-geocode request so stale responses NEVER overwrite newer pin
    if (geoAbortRef.current) {
      geoAbortRef.current.abort();
    }
    const ctrl = new AbortController();
    geoAbortRef.current = ctrl;
    const reqId = (geoReqIdRef.current += 1);

    setGeoLoading(true);
    try {
      const res = await fetch(
        `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${newLat}&lon=${newLng}&addressdetails=1`,
        { headers: { Accept: 'application/json' }, signal: ctrl.signal }
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (reqId !== geoReqIdRef.current) return; // stale response discarded

      setRawReverse(data);
      const ad = data?.address || {};
      const detectedCity = ad.city || ad.town || ad.municipality || ad.village || ad.county || ad.state_district || '';
      const detectedState = ad.state || '';
      const detectedPostal = ad.postcode || '';

      setAddress(data?.display_name || '');
      // Always update ALL components atomically from this same coordinate response (never mix old city/state!)
      setCity(detectedCity);
      setStateName(detectedState);
      setPostalCode(detectedPostal);
      setErrorMsg('');
      if (IS_DEV) {
        console.debug('[LocationTrace] Reverse geocode', { reqId, lat: newLat, lng: newLng, city: detectedCity, state: detectedState, postcode: detectedPostal, raw: data });
      }
    } catch (err) {
      if (err?.name === 'AbortError') return;
      setStatusMsg('Could not reverse-geocode automatically. Enter or edit the address manually.');
    } finally {
      if (reqId === geoReqIdRef.current) {
        setGeoLoading(false);
      }
    }
  };

  const ensureMarker = (newLat, newLng, zoom = 16) => {
    if (!mapRef.current) return;
    if (!markerRef.current) {
      const marker = L.marker([newLat, newLng], { draggable: true, icon: pinIcon }).addTo(mapRef.current);
      marker.on('dragend', () => {
        const pos = marker.getLatLng();
        const rLat = Number(pos.lat.toFixed(6));
        const rLng = Number(pos.lng.toFixed(6));
        setLat(rLat);
        setLng(rLng);
        setAccuracy(null);
        reverseGeocode(rLat, rLng);
      });
      markerRef.current = marker;
    } else {
      markerRef.current.setLatLng([newLat, newLng]);
    }
    mapRef.current.setView([newLat, newLng], zoom);
  };

  useEffect(() => {
    if (!open) return undefined;
    const validInit = initialLat != null && initialLng != null && Number.isFinite(Number(initialLat)) && Number.isFinite(Number(initialLng));
    const sLat = validInit ? Number(initialLat) : null;
    const sLng = validInit ? Number(initialLng) : null;

    setLat(sLat);
    setLng(sLng);
    setAccuracy(null);
    setGpsTimestamp(null);
    setRawGps(null);
    setRawReverse(null);
    setAddress(initialAddress || '');
    setCity(initialCity || '');
    setStateName('');
    setPostalCode('');
    setErrorMsg('');
    setStatusMsg(validInit ? 'Drag the pin, click the map, or use GPS to update.' : 'Click "Use My Location", search an address, or click the map to place a pin.');

    const timer = setTimeout(() => {
      if (!mapElRef.current) return;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        markerRef.current = null;
      }
      const center = validInit ? [sLat, sLng] : NEUTRAL_CENTER;
      const zoom = validInit ? 15 : 5;
      const map = L.map(mapElRef.current).setView(center, zoom);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 19,
      }).addTo(map);

      map.on('click', (e) => {
        const rLat = Number(e.latlng.lat.toFixed(6));
        const rLng = Number(e.latlng.lng.toFixed(6));
        ensureMarker(rLat, rLng, map.getZoom());
        setLat(rLat);
        setLng(rLng);
        setAccuracy(null);
        reverseGeocode(rLat, rLng);
      });

      mapRef.current = map;
      if (validInit) {
        ensureMarker(sLat, sLng, 15);
      }
      map.invalidateSize();
    }, 60);

    return () => {
      clearTimeout(timer);
      if (geoAbortRef.current) geoAbortRef.current.abort();
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        markerRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialLat, initialLng, initialAddress, initialCity]);

  const handleUseCurrentLocation = () => {
    setErrorMsg('');
    if (!navigator.geolocation) {
      setErrorMsg('Geolocation is not supported by your browser. Search or place the marker manually.');
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const rLat = Number(pos.coords.latitude.toFixed(6));
        const rLng = Number(pos.coords.longitude.toFixed(6));
        const acc = Math.round(pos.coords.accuracy);
        const ts = new Date(pos.timestamp).toISOString();

        setRawGps({ latitude: pos.coords.latitude, longitude: pos.coords.longitude, accuracy: pos.coords.accuracy, timestamp: ts });
        setAccuracy(acc);
        setGpsTimestamp(ts);
        setLat(rLat);
        setLng(rLng);
        ensureMarker(rLat, rLng, acc > 1000 ? 13 : 16);
        reverseGeocode(rLat, rLng);
        if (IS_DEV) {
          console.debug('[LocationTrace] Browser GPS', { lat: rLat, lng: rLng, accuracy_m: acc, timestamp: ts });
        }
        setStatusMsg(
          acc > 250
            ? `GPS accuracy is coarse (±${acc} m — likely Wi-Fi/IP estimate). Drag the pin to your exact entrance.`
            : `GPS location detected (±${acc} m accuracy). Verify address below before confirming.`
        );
        setLocating(false);
      },
      (err) => {
        setLocating(false);
        if (err.code === err.PERMISSION_DENIED) {
          setErrorMsg('Location permission denied. Search your address or click the map to drop a pin manually.');
        } else {
          setErrorMsg('GPS location unavailable. Please search your address or place the marker manually.');
        }
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 }
    );
  };

  const handleSearch = async (e) => {
    e?.preventDefault();
    if (!searchQuery.trim()) return;
    setSearching(true);
    setErrorMsg('');
    try {
      const res = await fetch(
        `https://nominatim.openstreetmap.org/search?format=jsonv2&q=${encodeURIComponent(searchQuery)}&limit=1&addressdetails=1`,
        { headers: { Accept: 'application/json' } }
      );
      if (!res.ok) throw new Error('Search failed');
      const items = await res.json();
      if (!items.length) {
        setErrorMsg('No matching address found. Try adding city or postal code.');
      } else {
        const item = items[0];
        const rLat = Number(Number(item.lat).toFixed(6));
        const rLng = Number(Number(item.lon).toFixed(6));
        setRawReverse(item);
        setAccuracy(null);
        setLat(rLat);
        setLng(rLng);
        ensureMarker(rLat, rLng, 16);
        const ad = item.address || {};
        setAddress(item.display_name || searchQuery);
        setCity(ad.city || ad.town || ad.municipality || ad.village || ad.county || ad.state_district || '');
        setStateName(ad.state || '');
        setPostalCode(ad.postcode || '');
        setStatusMsg('Location found! Drag the pin to fine-tune if needed.');
      }
    } catch {
      setErrorMsg('Address search is temporarily unavailable. Place the pin or enter your address manually.');
    } finally {
      setSearching(false);
    }
  };

  if (!open) return null;

  const canConfirm = address.trim().length > 0 && lat != null && lng != null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-forest-950/65 backdrop-blur-sm p-0 sm:p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Pick delivery location"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex flex-col w-full sm:max-w-2xl max-h-[90vh] rounded-t-[2rem] sm:rounded-[2rem] bg-cream-50 shadow-lift overflow-hidden"
      >
        <div className="flex items-center justify-between border-b border-forest-900/10 px-5 py-4 bg-white">
          <div className="flex items-center gap-2">
            <MapPin className="h-5 w-5 text-forest-800" />
            <div>
              <h3 className="font-display text-lg font-bold text-forest-950">Select Delivery Location</h3>
              <p className="text-[11px] text-forest-800/70">Saved address updates only after you confirm.</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {IS_DEV && (
              <button
                type="button"
                onClick={() => setShowDebug((v) => !v)}
                className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-1 text-[10px] font-bold text-amber-900"
                title="Developer-only location trace"
              >
                <Bug className="h-3 w-3" /> Dev Trace
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label="Close location picker"
              className="flex h-8 w-8 items-center justify-center rounded-full bg-cream-200 text-forest-900 hover:bg-cream-300"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-3.5">
          <form onSubmit={handleSearch} className="flex flex-wrap gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-forest-700/60" />
              <input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search street, area, landmark, or city…"
                className="w-full rounded-full border border-forest-900/15 bg-white pl-10 pr-4 py-2 text-xs outline-none focus:border-forest-700"
              />
            </div>
            <button type="submit" disabled={searching} className="btn-primary !py-2 !px-4 !text-xs">
              {searching ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Search'}
            </button>
            <button
              type="button"
              onClick={handleUseCurrentLocation}
              disabled={locating}
              className="btn-accent !py-2 !px-4 !text-xs"
            >
              {locating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Crosshair className="h-3.5 w-3.5" />}
              Use My Location
            </button>
          </form>

          {errorMsg && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
              {errorMsg}
            </div>
          )}
          {accuracy != null && accuracy > 250 && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950">
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-700" />
              <span>
                Reported GPS accuracy is <strong>±{accuracy} metres</strong>. Desktop/Wi-Fi positioning can be inaccurate — please drag the pin directly onto your exact location.
              </span>
            </div>
          )}
          {!errorMsg && statusMsg && (
            <div className="text-[11px] font-medium text-forest-800/75">{statusMsg}</div>
          )}

          <div className="relative h-64 sm:h-72 w-full overflow-hidden rounded-2xl border border-forest-900/15 bg-cream-200">
            <div ref={mapElRef} className="h-full w-full z-0" />
            {geoLoading && (
              <div className="absolute right-3 top-3 z-[400] inline-flex items-center gap-1 rounded-full bg-white/95 px-2.5 py-1 text-[10px] font-semibold text-forest-900 shadow">
                <Loader2 className="h-3 w-3 animate-spin" /> Reverse geocoding…
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-forest-800/75">
            <span>
              Marker: {lat != null && lng != null ? `${lat.toFixed(6)}, ${lng.toFixed(6)}` : 'No pin placed yet'}
            </span>
            {accuracy != null && <span>GPS Accuracy: ±{accuracy} m</span>}
          </div>

          {/* Temporary Developer-Only Debug Panel (excluded from production builds) */}
          {IS_DEV && showDebug && (
            <div className="rounded-2xl border border-amber-300 bg-amber-50/95 p-3 text-[10px] font-mono text-amber-950 space-y-1.5 overflow-x-auto">
              <div className="font-bold uppercase tracking-wide">Temporary Dev Location Trace</div>
              <div><strong>Raw Browser GPS:</strong> {rawGps ? JSON.stringify(rawGps) : 'Not requested yet'}</div>
              <div><strong>Marker Coords:</strong> {lat != null ? `${lat}, ${lng}` : 'null'}</div>
              <div><strong>Parsed Components:</strong> city={JSON.stringify(city)}, state={JSON.stringify(stateName)}, postal={JSON.stringify(postalCode)}</div>
              <div><strong>Saved DB Record:</strong> {savedDbLocation ? JSON.stringify(savedDbLocation) : 'n/a'}</div>
              <div><strong>Reverse Geocode Raw:</strong> {rawReverse ? JSON.stringify({ display_name: rawReverse.display_name, lat: rawReverse.lat, lon: rawReverse.lon, address: rawReverse.address }) : 'None'}</div>
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label className="text-[11px] font-semibold text-forest-900">Confirmed Address</label>
              <textarea
                rows={2}
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="Edit or refine your full delivery address"
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none focus:border-forest-700"
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-forest-900">City</label>
              <input
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[11px] font-semibold text-forest-900">State</label>
                <input
                  value={stateName}
                  onChange={(e) => setStateName(e.target.value)}
                  className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
                />
              </div>
              <div>
                <label className="text-[11px] font-semibold text-forest-900">Postal Code</label>
                <input
                  value={postalCode}
                  onChange={(e) => setPostalCode(e.target.value)}
                  className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
                />
              </div>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-forest-900/10 bg-white px-5 py-3.5">
          <button type="button" onClick={onClose} className="btn-ghost !text-xs">
            Cancel
          </button>
          <button
            type="button"
            disabled={!canConfirm}
            onClick={() => {
              const payload = {
                address: address.trim(),
                city: city.trim(),
                state: stateName.trim(),
                postal_code: postalCode.trim(),
                lat,
                lng,
                accuracy_m: accuracy,
                gps_timestamp: gpsTimestamp,
              };
              if (IS_DEV) {
                console.debug('[LocationTrace] Confirmed payload sent to parent', payload);
              }
              onConfirm(payload);
            }}
            className="btn-primary !text-xs"
          >
            <Check className="h-3.5 w-3.5" /> Confirm Location
          </button>
        </div>
      </div>
    </div>
  );
}
