import React, { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Check, Copy, Link2, RefreshCw, Share2, X } from 'lucide-react';

export default function GroupQrShareModal({
  groupName,
  restaurantName,
  inviteCode,
  inviteCodeHint,
  isHost = false,
  rotating = false,
  onRotate,
  onClose,
}) {
  const [qrUrl, setQrUrl] = useState('');
  const [copied, setCopied] = useState('');

  const shareUrl = inviteCode
    ? `${window.location.origin}/group-food-share?invite=${encodeURIComponent(inviteCode)}`
    : `${window.location.origin}/group-food-share`;

  useEffect(() => {
    if (!inviteCode) {
      setQrUrl('');
      return;
    }
    let cancelled = false;
    QRCode.toDataURL(shareUrl, {
      width: 240,
      margin: 2,
      color: { dark: '#0A2318', light: '#FFFFFF' },
    })
      .then((url) => {
        if (!cancelled) setQrUrl(url);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [inviteCode, shareUrl]);

  const copyText = async (label, value) => {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = value;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    setCopied(label);
    setTimeout(() => setCopied(''), 1800);
  };

  const shareMessage = `Join my Twiggy Genie food group "${groupName}" (${restaurantName})! Code: ${inviteCode}\n${shareUrl}`;
  const whatsappHref = `https://wa.me/?text=${encodeURIComponent(shareMessage)}`;

  const handleNativeShare = async () => {
    if (navigator.share) {
      try {
        await navigator.share({ title: `Join ${groupName}`, text: shareMessage, url: shareUrl });
      } catch {
        /* cancelled */
      }
    } else {
      copyText('link', shareUrl);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-forest-950/60 backdrop-blur-sm p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-3xl border border-forest-900/15 bg-white p-6 shadow-2xl space-y-4"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3 className="font-display text-xl font-bold text-forest-950">Invite Friends</h3>
            <p className="text-xs text-forest-800/70">
              {groupName} • {restaurantName}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-full p-1.5 text-forest-800/70 hover:bg-cream-100"
            aria-label="Close"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {inviteCode ? (
          <>
            {qrUrl && (
              <div className="flex justify-center">
                <div className="rounded-2xl border border-forest-900/10 bg-white p-3 shadow-sm">
                  <img src={qrUrl} alt={`QR code to join ${groupName}`} className="h-44 w-44" />
                </div>
              </div>
            )}

            <div className="space-y-2 text-xs">
              <div className="flex items-center justify-between gap-2 rounded-2xl border border-limeaccent-400/60 bg-limeaccent-400/10 px-3.5 py-2.5">
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wide text-forest-800/70">
                    Group Invite Code
                  </div>
                  <div className="font-mono text-base font-bold text-forest-950">{inviteCode}</div>
                </div>
                <button
                  type="button"
                  onClick={() => copyText('code', inviteCode)}
                  className="inline-flex items-center gap-1 rounded-xl bg-forest-800 px-3 py-1.5 text-[11px] font-semibold text-cream-50 hover:bg-forest-900"
                >
                  {copied === 'code' ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  {copied === 'code' ? 'Copied' : 'Copy'}
                </button>
              </div>

              <div className="flex items-center justify-between gap-2 rounded-2xl border border-forest-900/10 bg-cream-50 px-3.5 py-2">
                <span className="truncate font-mono text-[11px] text-forest-900">{shareUrl}</span>
                <button
                  type="button"
                  onClick={() => copyText('link', shareUrl)}
                  className="shrink-0 inline-flex items-center gap-1 rounded-lg border border-forest-900/15 bg-white px-2.5 py-1 text-[11px] font-semibold text-forest-900 hover:bg-cream-100"
                >
                  {copied === 'link' ? <Check className="h-3 w-3 text-emerald-700" /> : <Link2 className="h-3 w-3" />}
                  {copied === 'link' ? 'Copied' : 'Copy Link'}
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 pt-1">
              <a
                href={whatsappHref}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center justify-center gap-1.5 rounded-full bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-700 transition"
              >
                <Share2 className="h-3.5 w-3.5" /> WhatsApp Share
              </a>
              <button
                type="button"
                onClick={handleNativeShare}
                className="btn-secondary !py-2.5 !text-xs"
              >
                <Share2 className="h-3.5 w-3.5" /> Share Link
              </button>
            </div>
          </>
        ) : (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900 space-y-2">
            <p className="font-semibold">For security, raw invite codes are hashed and only shown when created or rotated.</p>
            {inviteCodeHint && (
              <p className="text-[11px]">Active code ends with <span className="font-mono font-bold">••••{inviteCodeHint}</span>.</p>
            )}
          </div>
        )}

        {isHost && onRotate && (
          <button
            type="button"
            disabled={rotating}
            onClick={onRotate}
            className="w-full inline-flex items-center justify-center gap-1.5 rounded-full border border-forest-900/15 bg-cream-50 px-4 py-2 text-xs font-semibold text-forest-900 hover:bg-cream-100 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${rotating ? 'animate-spin' : ''}`} />
            {inviteCode ? 'Rotate New Invite Code' : 'Generate New Invite Code & QR'}
          </button>
        )}
      </div>
    </div>
  );
}
