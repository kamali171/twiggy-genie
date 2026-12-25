import React from 'react';
import { ExternalLink, MapPin, Navigation } from 'lucide-react';

export default function GoogleMapEmbed({
  lat,
  lng,
  label = 'Restaurant Location',
  subtitle = '',
  height = 'h-56',
  zoom = 15,
  userLat = null,
  userLng = null,
}) {
  if (lat == null || lng == null) {
    return null;
  }

  const embedUrl = `https://maps.google.com/maps?q=${lat},${lng}&z=${zoom}&output=embed`;
  const openUrl = `https://www.google.com/maps/search/?api=1&query=${lat},${lng}`;
  const directionsUrl =
    userLat != null && userLng != null
      ? `https://www.google.com/maps/dir/?api=1&origin=${userLat},${userLng}&destination=${lat},${lng}`
      : `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;

  return (
    <div className="overflow-hidden rounded-3xl border border-forest-900/10 bg-white shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-forest-900/10 px-4 py-2.5 bg-cream-50">
        <div className="flex items-center gap-2 min-w-0">
          <MapPin className="h-4 w-4 shrink-0 text-emerald-700" />
          <div className="min-w-0">
            <div className="text-xs font-bold text-forest-950 truncate">{label}</div>
            {subtitle && <div className="text-[11px] text-forest-800/70 truncate">{subtitle}</div>}
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <a
            href={directionsUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 rounded-full bg-forest-800 px-3 py-1 text-[11px] font-semibold text-cream-50 hover:bg-forest-900 transition"
          >
            <Navigation className="h-3 w-3" /> Directions
          </a>
          <a
            href={openUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 rounded-full border border-forest-900/15 bg-white px-3 py-1 text-[11px] font-semibold text-forest-900 hover:bg-cream-100 transition"
          >
            <ExternalLink className="h-3 w-3" /> Open Map
          </a>
        </div>
      </div>
      <iframe
        title={`Google Map - ${label}`}
        src={embedUrl}
        className={`w-full ${height} border-0`}
        loading="lazy"
        referrerPolicy="no-referrer-when-downgrade"
        allowFullScreen
      />
    </div>
  );
}
