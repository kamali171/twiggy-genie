import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  CloudSun,
  Compass,
  Copy,
  Globe,
  History,
  Loader2,
  MessageSquare,
  MessageSquarePlus,
  Mic,
  Minus,
  Play,
  Plus,
  Send,
  Share2,
  RotateCcw,
  BookOpen,
  UsersRound,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  User,
  Volume2,
  VolumeX,
  Wrench,
  X,
} from 'lucide-react';
import { API_BASE_URL, agentApi, cartApi, getStoredToken } from '../api/client';
import DishCard from '../components/DishCard';
import DishImage from '../components/DishImage';
import { AllergenStatusBadge, CrossContactBadge } from '../components/AllergenBadge';

const SHOW_DEV_TRACE = import.meta.env.VITE_SHOW_DEV_TRACE === 'true';

const VOICE_LANGUAGES = [
  { code: 'auto', label: 'Auto-detect' },
  { code: 'en-IN', label: 'English' },
  { code: 'ta-IN', label: 'தமிழ் (Tamil)' },
  { code: 'ta-Latn', label: 'Tanglish' },
  { code: 'ml-IN', label: 'മലയാളം (Malayalam)' },
  { code: 'ml-Latn', label: 'Manglish' },
  { code: 'hi-IN', label: 'हिन्दी (Hindi)' },
  { code: 'hi-Latn', label: 'Hinglish' },
  { code: 'kn-IN', label: 'ಕನ್ನಡ (Kannada)' },
  { code: 'kn-Latn', label: 'Kanglish' },
  { code: 'te-IN', label: 'తెలుగు (Telugu)' },
  { code: 'mr-IN', label: 'मराठी (Marathi)' },
  { code: 'bn-IN', label: 'বাংলা (Bengali)' },
  { code: 'fr-FR', label: 'Français (French)' },
  { code: 'it-IT', label: 'Italiano (Italian)' },
  { code: 'es-ES', label: 'Español (Spanish)' },
  { code: 'de-DE', label: 'Deutsch (German)' },
];

// Exactly three primary AI suggestions shown below the initial welcome message
const MAIN_SUGGESTIONS = [
  {
    id: 'discover',
    title: 'Discover Food',
    prompt: 'Find something delicious for me today.',
    icon: Compass,
  },
  {
    id: 'smart',
    title: 'Smart Food Suggestions',
    prompt: 'What should I eat today based on my mood and weather?',
    icon: CloudSun,
  },
  {
    id: 'personal',
    title: 'Personal Food Assistant',
    prompt: 'Suggest something based on my previous orders and preferences.',
    icon: History,
  },
];

function langLabel(code) {
  return VOICE_LANGUAGES.find((l) => l.code === code)?.label || code;
}

function ttsLangCode(code) {
  if (!code || code === 'auto') return 'en-IN';
  if (code === 'ta-Latn') return 'en-IN';
  if (code === 'ml-Latn') return 'en-IN';
  if (code === 'kn-Latn') return 'en-IN';
  if (code === 'hi-Latn') return 'hi-IN';
  return code;
}

function renderInlineFormatting(text) {
  const parts = (text || '').split(/(\*\*.*?\*\*|`.*?`|\*.*?\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={idx} className="font-semibold">{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code key={idx} className="rounded bg-forest-900/10 px-1.5 py-0.5 text-[11px] font-mono">
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return <em key={idx} className="italic opacity-90">{part.slice(1, -1)}</em>;
    }
    return <span key={idx}>{part}</span>;
  });
}

function renderBoldText(text) {
  const raw = text || '';
  const blocks = [];
  const lines = raw.split('\n');
  let i = 0;
  let k = 0;

  while (i < lines.length) {
    const line = lines[i];
    // 1. Fenced code block (```lang ... ```)
    if (line.trim().startsWith('```')) {
      const lang = line.trim().slice(3).trim();
      const codeLines = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      blocks.push(
        <div key={`code_${k++}`} className="my-2 overflow-hidden rounded-xl border border-forest-900/15 bg-forest-950 text-cream-50">
          {lang && (
            <div className="border-b border-white/10 px-3 py-1 text-[10px] font-mono uppercase tracking-wider text-limeaccent-300/90">
              {lang}
            </div>
          )}
          <pre className="overflow-x-auto px-3 py-2.5 text-[11.5px] leading-relaxed font-mono">
            <code>{codeLines.join('\n')}</code>
          </pre>
        </div>
      );
      continue;
    }

    // 2. Markdown table (| col | col | followed by | --- | --- |)
    if (
      line.includes('|') &&
      i + 1 < lines.length &&
      /^\|?[\s:|\-]+\|?$/.test(lines[i + 1].trim()) &&
      lines[i + 1].includes('-')
    ) {
      const parseRow = (r) =>
        r.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
      const headers = parseRow(line);
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].includes('|') && lines[i].trim() !== '') {
        rows.push(parseRow(lines[i]));
        i += 1;
      }
      blocks.push(
        <div key={`tbl_${k++}`} className="my-2 overflow-x-auto rounded-xl border border-forest-900/12">
          <table className="min-w-full border-collapse text-left text-xs">
            <thead className="bg-cream-100 text-forest-950">
              <tr>
                {headers.map((h, hi) => (
                  <th key={hi} className="border-b border-forest-900/10 px-2.5 py-1.5 font-semibold whitespace-nowrap">
                    {renderInlineFormatting(h)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, ri) => (
                <tr key={ri} className={ri % 2 === 1 ? 'bg-cream-50/60' : 'bg-white'}>
                  {headers.map((_, ci) => (
                    <td key={ci} className="border-b border-forest-900/5 px-2.5 py-1.5 text-forest-900">
                      {renderInlineFormatting(row[ci] ?? '')}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // 3. Heading (#, ##, ###)
    const hMatch = line.match(/^(#{1,3})\s+(.*)$/);
    if (hMatch) {
      const lvl = hMatch[1].length;
      const cls =
        lvl === 1 ? 'text-base font-bold mt-2 mb-1' : lvl === 2 ? 'text-sm font-bold mt-2 mb-0.5' : 'text-xs font-bold uppercase tracking-wide mt-2 mb-0.5 text-forest-800';
      blocks.push(
        <div key={`h_${k++}`} className={cls}>
          {renderInlineFormatting(hMatch[2])}
        </div>
      );
      i += 1;
      continue;
    }

    // 4. Unordered list block (- item / * item)
    if (/^\s*[-*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*]\s+/, ''));
        i += 1;
      }
      blocks.push(
        <ul key={`ul_${k++}`} className="my-1.5 list-disc pl-5 space-y-0.5">
          {items.map((it, idx) => (
            <li key={idx}>{renderInlineFormatting(it)}</li>
          ))}
        </ul>
      );
      continue;
    }

    // 5. Ordered list block (1. item)
    if (/^\s*\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ''));
        i += 1;
      }
      blocks.push(
        <ol key={`ol_${k++}`} className="my-1.5 list-decimal pl-5 space-y-0.5">
          {items.map((it, idx) => (
            <li key={idx}>{renderInlineFormatting(it)}</li>
          ))}
        </ol>
      );
      continue;
    }

    // 6. Blank line spacer
    if (!line.trim()) {
      i += 1;
      continue;
    }

    // 7. Standard paragraph
    blocks.push(
      <p key={`p_${k++}`} className={blocks.length > 0 ? 'mt-1.5' : ''}>
        {renderInlineFormatting(line)}
      </p>
    );
    i += 1;
  }
  return blocks;
}

function responseModeBadge(m) {
  if (!m || m.role !== 'assistant' || m.isGreeting || m.isError || m.streaming) return null;
  const mode = (m.llmMode || '').toLowerCase();
  if (mode.startsWith('groq:') || mode.startsWith('gemini:')) {
    const label = mode.startsWith('groq:') ? 'AI • Groq' : 'AI • Gemini';
    return { label, cls: 'bg-emerald-100/80 text-emerald-800 border-emerald-200' };
  }
  if (mode === 'mcp_direct' || mode === 'live_introspection') {
    return { label: 'Verified Live Data', cls: 'bg-limeaccent-400/25 text-forest-900 border-limeaccent-500/35' };
  }
  if (mode === 'deterministic_fallback') {
    return { label: 'Offline Fallback', cls: 'bg-amber-100/80 text-amber-900 border-amber-200' };
  }
  return null;
}

function RestaurantsPagedGrid({ restaurants, onOpenMenu }) {
  const [visibleCount, setVisibleCount] = useState(12);
  const shown = restaurants.slice(0, visibleCount);
  const remaining = restaurants.length - shown.length;
  return (
    <div className="w-full space-y-2">
      <div className="flex items-center justify-between text-[11px] font-semibold text-forest-800/80 px-1">
        <span>Showing {shown.length} of {restaurants.length} restaurant{restaurants.length === 1 ? '' : 's'}</span>
      </div>
      <div className="grid w-full gap-2.5 sm:grid-cols-2">
        {shown.map((r) => (
          <button
            key={r.id}
            onClick={() => onOpenMenu(r.id)}
            className="overflow-hidden rounded-2xl border border-forest-900/10 bg-white/95 text-left shadow-card transition hover:border-forest-800/30 hover:shadow-lift"
          >
            {r.image_url && (
              <div className="h-24 w-full bg-cream-200 overflow-hidden">
                <img
                  src={r.image_url}
                  alt={r.name}
                  loading="lazy"
                  className="h-full w-full object-cover"
                />
              </div>
            )}
            <div className="p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-sm text-forest-950 truncate">{r.name}</span>
                <span className="text-[11px] font-bold text-emerald-700 shrink-0">★ {r.rating}</span>
              </div>
              <div className="mt-0.5 text-[11px] text-forest-800/75 truncate">
                {r.id} • {r.cuisine} • {r.city}{r.state ? `, ${r.state}` : ''}
              </div>
              <div className="mt-1 flex items-center gap-2 text-[10px] font-semibold">
                <span className={r.is_open ? 'text-emerald-700' : 'text-rose-700'}>
                  {r.is_open ? 'Open' : 'Closed'}
                </span>
                <span className="text-forest-800/65">
                  {r.eta_minutes != null ? `~${r.eta_minutes} min` : 'ETA unavailable'}
                </span>
              </div>
            </div>
          </button>
        ))}
      </div>
      {remaining > 0 && (
        <div className="flex items-center gap-2 pt-1">
          <button
            type="button"
            onClick={() => setVisibleCount((n) => n + 12)}
            className="rounded-full border border-forest-900/15 bg-white px-4 py-1.5 text-xs font-semibold text-forest-900 hover:bg-cream-100 transition"
          >
            Load More ({remaining} left)
          </button>
          <button
            type="button"
            onClick={() => setVisibleCount(restaurants.length)}
            className="rounded-full px-3 py-1.5 text-xs font-semibold text-forest-800 underline hover:text-forest-950"
          >
            Show All ({restaurants.length})
          </button>
        </div>
      )}
    </div>
  );
}

function makeGreeting(user) {
  const firstName = user?.name?.split(' ')[0] || 'there';
  const allergens = user?.allergens?.length ? ` and avoid **${user.allergens.join(', ')}**` : '';
  return `Hi ${firstName}! I'm **Twiggy Genie**, your personal AI food companion. I remember your **${
    user?.diet || 'veg'
  }** preference${allergens} in **${
    user?.city || 'Bengaluru'
  }**. Type or speak naturally in **any language** — Tamil, Malayalam, Hindi, Kannada, English, French, Italian, Tanglish, Manglish, Hinglish & more.`;
}

function formatDuration(sec) {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export default function ChatView({
  initialPrompt,
  onClearInitialPrompt,
  user,
  cart,
  onAddToCart,
  onRefreshCart,
  onOpenMenu,
  onGoToOrders,
  onNavigate,
  onOpenDish,
  repeatIds,
  repeatBusyId,
  onToggleRepeat,
}) {
  const [sessionId, setSessionId] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [isOffline, setIsOffline] = useState(
    typeof navigator !== 'undefined' ? !navigator.onLine : false
  );
  const [language, setLanguage] = useState('auto');
  const [voiceReply, setVoiceReply] = useState(false);
  const hydratedUserRef = useRef(null);
  const sendingRef = useRef(false);
  const abortRef = useRef(null);
  const openSeqRef = useRef(0);

  const activeChatKey = user?.id ? `twiggy_active_chat_${user.id}` : null;

  // Voice recording & transcription state
  const [recording, setRecording] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [transcribing, setTranscribing] = useState(false);
  const [voiceNote, setVoiceNote] = useState('');
  const [voiceError, setVoiceError] = useState('');
  const [transcriptMeta, setTranscriptMeta] = useState(null); // { detectedLanguage, provider }
  const mediaRecorderRef = useRef(null);
  const mediaStreamRef = useRef(null);
  const audioChunksRef = useRef([]);
  const recordTimerRef = useRef(null);
  const cancelRecordRef = useRef(false);
  const speechFallbackRef = useRef(null);

  // Message hover actions state
  const [copiedId, setCopiedId] = useState(null);
  const [speakingId, setSpeakingId] = useState(null);
  const [reactions, setReactions] = useState({}); // { [msgId]: 'up' | 'down' }

  const [liveTrace, setLiveTrace] = useState([]);
  const [messages, setMessages] = useState([
    {
      id: 'greeting',
      role: 'assistant',
      isGreeting: true,
      text: makeGreeting(user),
      safetyFlags: [],
      toolCalls: [],
    },
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [highValAck, setHighValAck] = useState(false);
  const endRef = useRef(null);
  const inputRef = useRef(null);
  const sentInitialPromptRef = useRef(null);

  const showWelcomeSuggestions = messages.length === 1 && messages[0]?.isGreeting;

  const makeWelcomeList = () => [
    {
      id: 'greeting',
      role: 'assistant',
      isGreeting: true,
      text: makeGreeting(user),
      safetyFlags: [],
      toolCalls: [],
    },
  ];

  const refreshConversations = async (currentSid = sessionId) => {
    if (typeof navigator !== 'undefined' && !navigator.onLine) {
      setIsOffline(true);
      setHistoryError('You appear to be offline. Reconnect to load saved chats.');
      return null;
    }
    setHistoryLoading(true);
    setHistoryError('');
    try {
      const res = await agentApi.listConversations(new Date().getTimezoneOffset(), 30, null);
      const list = (res?.conversations || []).filter(
        (c) => (c.message_count || 0) > 0 || c.id === currentSid
      );
      setConversations(list);
      return list;
    } catch {
      setHistoryError(
        typeof navigator !== 'undefined' && !navigator.onLine
          ? 'You appear to be offline. Reconnect to load saved chats.'
          : 'Could not load chat history. Please retry.'
      );
      return null;
    } finally {
      setHistoryLoading(false);
    }
  };

  const openConversation = async (convId) => {
    if (!convId) return false;
    const seq = ++openSeqRef.current;
    abortRef.current?.abort();
    abortRef.current = null;
    sendingRef.current = false;
    setLoading(false);
    setLiveTrace([]);
    stopSpeech();
    setHistoryLoading(true);
    setHistoryError('');
    try {
      const detail = await agentApi.getConversation(convId);
      if (seq !== openSeqRef.current) return false;
      setSessionId(detail.id);
      if (activeChatKey) localStorage.setItem(activeChatKey, detail.id);
      setReactions(detail.reactions || {});
      const restored = (detail.messages || []).map((m) => ({
        id: m.id,
        role: m.role,
        text: m.text,
        intent: m.intent,
        detectedLanguage: m.detectedLanguage,
        navigateTo: m.navigateTo || null,
        navigateSection: m.navigateSection || null,
        recommendations: m.recommendations || [],
        restaurants: m.restaurants || [],
        safetyFlags: m.safetyFlags || [],
        toolCalls: m.toolCalls || [],
        trace: m.trace || null,
        llmMode: m.llmMode || null,
        capability: m.capability || null,
        riskLevel: m.riskLevel || null,
        sources: m.sources || [],
        groupSummary: m.groupSummary || null,
        streaming: false,
      }));
      setMessages(restored.length ? [...makeWelcomeList(), ...restored] : makeWelcomeList());
      setInput('');
      setHighValAck(false);
      setVoiceNote('');
      setVoiceError('');
      setTranscriptMeta(null);
      setConfirmDeleteId(null);
      setHistoryOpen(false);
      refreshConversations(detail.id);
      return true;
    } catch {
      if (seq === openSeqRef.current) {
        setVoiceError('Could not load the selected conversation.');
      }
      return false;
    } finally {
      if (seq === openSeqRef.current) {
        setHistoryLoading(false);
      }
    }
  };

  // Track browser online/offline state for reliable history UX
  useEffect(() => {
    const onOnline = () => {
      setIsOffline(false);
      setHistoryError('');
      refreshConversations(sessionId);
    };
    const onOffline = () => setIsOffline(true);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId]);

  // Restore exact active chat (or most recently active) from PostgreSQL on load/refresh
  useEffect(() => {
    if (!user?.id || hydratedUserRef.current === user.id) return;
    hydratedUserRef.current = user.id;
    (async () => {
      if (initialPrompt) {
        refreshConversations(null);
        return;
      }
      const savedId = activeChatKey ? localStorage.getItem(activeChatKey) : null;
      if (savedId === '__new__') {
        setSessionId(null);
        setMessages(makeWelcomeList());
        refreshConversations(null);
        return;
      }
      if (savedId) {
        const opened = await openConversation(savedId);
        if (opened) return;
        if (activeChatKey) localStorage.removeItem(activeChatKey);
      }
      const list = await refreshConversations(null);
      const latestWithMessages = (list || []).find((c) => (c.message_count || 0) > 0);
      if (latestWithMessages?.id) {
        await openConversation(latestWithMessages.id);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  useEffect(() => {
    setMessages((prev) =>
      prev.map((m, idx) => (idx === 0 && m.isGreeting ? { ...m, text: makeGreeting(user) } : m))
    );
  }, [user?.name, user?.diet, user?.city, user?.allergens?.join(',')]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading, liveTrace]);

  // Clean up audio streams, timers, active SSE stream, and speech synthesis on unmount
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      cleanupAudioStream();
      speechFallbackRef.current?.stop?.();
      window.speechSynthesis?.cancel();
    };
  }, []);

  const cleanupAudioStream = () => {
    if (recordTimerRef.current) {
      clearInterval(recordTimerRef.current);
      recordTimerRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
    mediaRecorderRef.current = null;
    audioChunksRef.current = [];
  };

  const stopSpeech = () => {
    try {
      window.speechSynthesis?.cancel();
    } catch {
      /* ignore */
    }
    setSpeakingId(null);
  };

  const speakMessage = (msgId, rawText, langOverride) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      setVoiceError('Speech playback is not supported in this browser.');
      return;
    }
    if (speakingId === msgId) {
      stopSpeech();
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const plain = (rawText || '').replace(/[*`_#]/g, '').replace(/₹/g, 'rupees ').replace(/`[^`]+`/g, '');
      const utter = new SpeechSynthesisUtterance(plain.slice(0, 600));
      const targetLang = ttsLangCode(langOverride || (language === 'auto' ? 'en-IN' : language));
      utter.lang = targetLang;
      const voices = window.speechSynthesis.getVoices?.() || [];
      const exact = voices.find((v) => v.lang?.toLowerCase() === targetLang.toLowerCase());
      const prefix = voices.find((v) => v.lang?.toLowerCase().startsWith(targetLang.slice(0, 2).toLowerCase()));
      if (exact || prefix) utter.voice = exact || prefix;
      utter.rate = 1.0;
      utter.onend = () => setSpeakingId(null);
      utter.onerror = () => setSpeakingId(null);
      setSpeakingId(msgId);
      window.speechSynthesis.speak(utter);
    } catch {
      setSpeakingId(null);
    }
  };

  const handleCopyMessage = async (msgId, text) => {
    const plain = (text || '').trim();
    try {
      await navigator.clipboard.writeText(plain);
      setCopiedId(msgId);
      setTimeout(() => setCopiedId((cur) => (cur === msgId ? null : cur)), 1800);
    } catch {
      // Fallback for non-secure contexts
      const ta = document.createElement('textarea');
      ta.value = plain;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
      setCopiedId(msgId);
      setTimeout(() => setCopiedId((cur) => (cur === msgId ? null : cur)), 1800);
    }
  };

  const handleReaction = async (msg, reaction) => {
    const msgId = msg.id;
    if (!msgId) return;
    const nextReaction = reactions[msgId] === reaction ? 'none' : reaction;
    setReactions((prev) => ({
      ...prev,
      [msgId]: nextReaction === 'none' ? undefined : nextReaction,
    }));
    if (sessionId && !msg.isGreeting && !msg.streaming) {
      try {
        await agentApi.saveFeedback({
          session_id: sessionId,
          message_id: msgId,
          reaction: nextReaction,
          message_preview: (msg.text || '').slice(0, 200),
        });
      } catch {
        /* keep local feedback UX smooth */
      }
    }
  };

  const sendMessage = async (text, extra = {}) => {
    const trimmed = (text || '').trim();
    if (!trimmed || loading || sendingRef.current || transcribing) return;
    sendingRef.current = true;
    stopSpeech();
    if (!extra.confirm_order) {
      setMessages((prev) => [...prev, { id: `user_${Date.now()}`, role: 'user', text: trimmed }]);
    }
    setInput('');
    setVoiceNote('');
    setVoiceError('');
    setTranscriptMeta(null);
    setLiveTrace([]);
    setLoading(true);

    const streamMsgId = `stream_${Date.now()}`;
    const clientMessageId =
      typeof crypto !== 'undefined' && crypto.randomUUID
        ? crypto.randomUUID()
        : `cm_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
    const controller = new AbortController();
    abortRef.current = controller;

    setMessages((prev) => [
      ...prev,
      { role: 'assistant', id: streamMsgId, text: '', streaming: true, toolCalls: [], safetyFlags: [] },
    ]);

    try {
      const token = getStoredToken();
      const headers = { 'Content-Type': 'application/json' };
      if (token) headers['X-User-Token'] = token;

      const resp = await fetch(`${API_BASE_URL}/agent/chat/stream`, {
        method: 'POST',
        headers,
        signal: controller.signal,
        body: JSON.stringify({
          message: trimmed,
          session_id: sessionId,
          language,
          client_message_id: clientMessageId,
          ...extra,
        }),
      });

      if (!resp.ok || !resp.body) {
        const errJson = await resp.json().catch(() => ({}));
        throw new Error(errJson.detail || `HTTP ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let streamedText = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() || '';

        for (const rawEv of events) {
          const line = rawEv.trim();
          if (!line.startsWith('data:')) continue;
          const ev = JSON.parse(line.slice(5).trim());

          if (ev.type === 'status') {
            if (ev.session_id) {
              setSessionId(ev.session_id);
              if (activeChatKey) localStorage.setItem(activeChatKey, ev.session_id);
            }
            const label = ev.status_message || `Checking ${ev.capability_label || ev.intent || ev.stage}…`;
            setMessages((prev) =>
              prev.map((m) => (m.id === streamMsgId && !m.text ? { ...m, statusMessage: label } : m))
            );
            setLiveTrace((t) => [...t, `Detected: ${ev.intent || ev.stage}${ev.detected_language ? ` (${ev.detected_language})` : ''}`]);
          } else if (ev.type === 'tool_start') {
            setLiveTrace((t) => [...t, `Running MCP: ${ev.tool}…`]);
          } else if (ev.type === 'tool_done') {
            setLiveTrace((t) => [...t, `${ev.tool}: ${ev.ok ? 'done' : 'blocked'}`]);
          } else if (ev.type === 'token') {
            streamedText += ev.text;
            setMessages((prev) =>
              prev.map((m) => (m.id === streamMsgId ? { ...m, text: streamedText } : m))
            );
          } else if (ev.type === 'final') {
            const res = ev.data;
            const finalId = res.message_id || streamMsgId;
            setSessionId(res.session_id);
            if (activeChatKey && res.session_id) {
              localStorage.setItem(activeChatKey, res.session_id);
            }
            refreshConversations(res.session_id);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === streamMsgId
                  ? {
                      id: finalId,
                      role: 'assistant',
                      text: res.reply,
                      intent: res.intent,
                      detectedLanguage: res.detected_language,
                      recommendations: res.recommendations || [],
                      restaurants: res.restaurants || [],
                      cart: res.cart,
                      orderPreview: res.order_preview,
                      order: res.order,
                      weather: res.weather,
                      trace: res.trace,
                      safetyFlags: res.safety_flags || [],
                      toolCalls: res.tool_calls || [],
                      requiresConfirmation: res.requires_confirmation,
                      llmMode: res.llm_mode,
                      navigateTo: res.navigate_to || null,
                      navigateSection: res.navigate_section || null,
                      capability: res.capability || null,
                      sources: res.sources || [],
                      groupSummary: res.group_summary || null,
                      statusMessage: null,
                      streaming: false,
                    }
                  : m
              )
            );
            if (res.intent === 'navigate_website' && res.navigate_to && onNavigate) {
              setTimeout(() => onNavigate(res.navigate_to, res.navigate_section), 350);
            }
            if (voiceReply) {
              speakMessage(finalId, res.reply, res.detected_language);
            }
            if (res.cart || res.order) {
              onRefreshCart();
            }
            if (res.order) {
              setHighValAck(false);
            }
          } else if (ev.type === 'error') {
            throw new Error(ev.detail || 'Streaming error');
          }
        }
      }
    } catch (err) {
      if (err?.name === 'AbortError') return;
      const offlineMsg =
        typeof navigator !== 'undefined' && !navigator.onLine
          ? 'You appear to be offline. Reconnect and retry.'
          : err.message;
      setMessages((prev) =>
        prev.map((m) =>
          m.id === streamMsgId
            ? {
                id: streamMsgId,
                role: 'assistant',
                text: `Sorry, something went wrong reaching AI Genie: ${offlineMsg}.`,
                isError: true,
                retryPrompt: trimmed,
                streaming: false,
              }
            : m
        )
      );
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setLoading(false);
        setLiveTrace([]);
        sendingRef.current = false;
      }
    }
  };

  useEffect(() => {
    if (initialPrompt && sentInitialPromptRef.current !== initialPrompt) {
      sentInitialPromptRef.current = initialPrompt;
      sendMessage(initialPrompt);
      onClearInitialPrompt?.();
    } else if (!initialPrompt) {
      sentInitialPromptRef.current = null;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialPrompt]);

  const handleNewChat = async () => {
    const seq = ++openSeqRef.current;
    abortRef.current?.abort();
    abortRef.current = null;
    sendingRef.current = false;
    setLoading(false);
    setLiveTrace([]);
    stopSpeech();
    setSessionId(null);
    if (activeChatKey) localStorage.setItem(activeChatKey, '__new__');
    setReactions({});
    setInput('');
    setTranscriptMeta(null);
    setVoiceNote('');
    setVoiceError('');
    setHighValAck(false);
    setConfirmDeleteId(null);
    setHistoryOpen(false);
    setMessages(makeWelcomeList());
    inputRef.current?.focus();

    try {
      const created = await agentApi.createConversation();
      if (seq === openSeqRef.current && created?.id) {
        setSessionId(created.id);
        if (activeChatKey) localStorage.setItem(activeChatKey, created.id);
      }
    } catch {
      /* Offline or transient failure: first sent message creates a fresh server ID */
    }
    refreshConversations(null);
  };

  const handleDeleteConversation = async (convId) => {
    if (!convId || deletingId) return;
    setDeletingId(convId);
    setHistoryError('');
    try {
      await agentApi.deleteConversation(convId);
      setConversations((prev) => prev.filter((c) => c.id !== convId));
      setConfirmDeleteId(null);
      if (convId === sessionId) {
        await handleNewChat();
      }
    } catch {
      setHistoryError('Could not delete conversation. Please try again.');
    } finally {
      setDeletingId(null);
    }
  };

  const handleCartInlineMutate = async (payload) => {
    try {
      await cartApi.mutate(payload);
      onRefreshCart();
    } catch {
      /* handled by parent */
    }
  };

  // Fallback to browser Web Speech API when backend Whisper is unreachable/unconfigured
  const startBrowserSpeechFallback = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setVoiceError('Neither Groq Whisper nor browser speech recognition is available. Please type your message.');
      return;
    }
    const rec = new SpeechRecognition();
    rec.lang = language === 'auto' ? 'en-IN' : ttsLangCode(language);
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    speechFallbackRef.current = rec;
    setVoiceError('');
    rec.onstart = () => {
      setRecording(true);
      setVoiceNote(`Listening via browser fallback (${langLabel(rec.lang)})…`);
    };
    rec.onerror = (e) => {
      setRecording(false);
      setVoiceError(`Microphone error: ${e.error}.`);
      setVoiceNote('');
    };
    rec.onend = () => setRecording(false);
    rec.onresult = (event) => {
      const transcript = (event.results?.[0]?.[0]?.transcript || '').trim();
      if (transcript) {
        setInput(transcript);
        setTranscriptMeta({ detectedLanguage: rec.lang, provider: 'browser_speech' });
        setVoiceNote('Review or edit the transcription below, then press Send.');
        inputRef.current?.focus();
      }
    };
    rec.start();
  };

  const startVoiceRecording = async () => {
    setVoiceError('');
    setVoiceNote('');
    setTranscriptMeta(null);
    stopSpeech();

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      startBrowserSpeechFallback();
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;
      cancelRecordRef.current = false;
      audioChunksRef.current = [];

      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : MediaRecorder.isTypeSupported('audio/webm')
        ? 'audio/webm'
        : '';
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          audioChunksRef.current.push(ev.data);
        }
      };

      recorder.onstop = async () => {
        const shouldCancel = cancelRecordRef.current;
        const blob = new Blob(audioChunksRef.current, { type: recorder.mimeType || 'audio/webm' });
        cleanupAudioStream();
        setRecording(false);
        setRecordingSeconds(0);

        if (shouldCancel) {
          setVoiceNote('Recording cancelled.');
          return;
        }
        if (blob.size < 600) {
          setVoiceError('Recording was too short. Hold and speak clearly, then tap Stop.');
          return;
        }

        // Step 2 & 3: Transcribe via Groq Whisper and display editable text BEFORE sending
        setTranscribing(true);
        setVoiceNote('Transcribing speech with multilingual Whisper…');
        try {
          const res = await agentApi.transcribe(blob, language);
          if (res?.ok && res.text) {
            setInput(res.text);
            setTranscriptMeta({
              detectedLanguage: res.detected_language || 'auto',
              provider: res.provider || 'groq_whisper',
            });
            setVoiceNote('Transcription ready — edit if needed, then press Send.');
            inputRef.current?.focus();
          } else {
            setVoiceNote('');
            setVoiceError(res?.error || 'Could not transcribe audio. You can edit/type your message instead.');
          }
        } catch (err) {
          setVoiceNote('');
          setVoiceError(`Transcription failed: ${err.response?.data?.detail || err.message}`);
        } finally {
          setTranscribing(false);
        }
      };

      recorder.start();
      setRecording(true);
      setRecordingSeconds(0);
      recordTimerRef.current = setInterval(() => {
        setRecordingSeconds((s) => s + 1);
      }, 1000);
    } catch (err) {
      cleanupAudioStream();
      setRecording(false);
      if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
        setVoiceError('Microphone access was denied. Allow microphone permission in your browser settings and try again.');
      } else {
        setVoiceError(`Could not start microphone: ${err.message}`);
      }
    }
  };

  const stopVoiceRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      cancelRecordRef.current = false;
      mediaRecorderRef.current.stop();
    } else if (speechFallbackRef.current) {
      speechFallbackRef.current.stop();
      setRecording(false);
    }
  };

  const cancelVoiceRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      cancelRecordRef.current = true;
      mediaRecorderRef.current.stop();
    } else if (speechFallbackRef.current) {
      speechFallbackRef.current.abort?.();
      setRecording(false);
      setVoiceNote('Recording cancelled.');
    }
  };

  const handleConfirmPreview = (preview) => {
    if (preview.high_value_confirmation_required && !highValAck) return;
    sendMessage('Yes, place the order', {
      confirm_order: true,
      confirmation_token: preview.confirmation_id || preview.confirmation_token,
      high_value_confirmed: preview.high_value_confirmation_required ? highValAck : false,
    });
  };

  return (
    <div className="grid gap-4 lg:grid-cols-12 lg:h-full lg:min-h-0">
      {/* Main Chat Column */}
      <div className="lg:col-span-8 flex flex-col glass-panel rounded-3xl overflow-hidden min-h-[480px] h-[calc(100dvh-90px)] lg:h-full lg:min-h-0">
        {/* Compact Header (single horizontal row on desktop) */}
        <div className="shrink-0 flex flex-wrap sm:flex-nowrap items-center justify-between gap-2 border-b border-forest-900/10 bg-forest-900 px-4 py-2.5 text-cream-50">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-limeaccent-400 text-forest-950">
              <Bot className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="font-display text-sm sm:text-base font-bold leading-tight truncate">
                Twiggy Genie Assistant
              </div>
              <div className="text-[10px] text-limeaccent-300/90 flex items-center gap-1.5 truncate">
                <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-limeaccent-400" />
                Live SSE • Auto-detect multilingual • Voice &amp; Weather
              </div>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            <div className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-1 text-[11px]">
              <Globe className="h-3.5 w-3.5 text-limeaccent-300" />
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                aria-label="Preferred language"
                className="bg-transparent text-cream-50 outline-none text-[11px] font-medium cursor-pointer"
              >
                {VOICE_LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code} className="text-forest-950">
                    {l.label}
                  </option>
                ))}
              </select>
            </div>
            <button
              onClick={() => {
                if (voiceReply) stopSpeech();
                setVoiceReply((v) => !v);
              }}
              title={voiceReply ? 'Mute automatic voice replies' : 'Speak AI replies aloud automatically'}
              className={`inline-flex h-8 w-8 items-center justify-center rounded-full transition ${
                voiceReply ? 'bg-limeaccent-400 text-forest-950' : 'bg-white/10 text-cream-50 hover:bg-white/20'
              }`}
            >
              {voiceReply ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
            </button>
            <button
              type="button"
              onClick={() => {
                const next = !historyOpen;
                setHistoryOpen(next);
                setConfirmDeleteId(null);
                if (next) refreshConversations(sessionId);
              }}
              title="Open Chat History"
              className={`inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-[11px] font-semibold transition ${
                historyOpen ? 'bg-limeaccent-400 text-forest-950' : 'bg-white/10 text-cream-50 hover:bg-white/20'
              }`}
            >
              <History className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Chats</span>
            </button>
            <button
              type="button"
              onClick={handleNewChat}
              title="Start a New Chat"
              className="inline-flex items-center gap-1 rounded-full bg-limeaccent-400 px-3 py-1.5 text-[11px] font-bold text-forest-950 hover:bg-limeaccent-300 transition"
            >
              <MessageSquarePlus className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">New Chat</span>
            </button>
          </div>
        </div>

        {/* Full Persistent Chat History Panel */}
        {historyOpen && (
          <div className="shrink-0 border-b border-forest-900/10 bg-cream-100/95 px-4 py-3 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-[11px] font-bold uppercase tracking-wide text-forest-900">
                  Chat History
                </span>
                {isOffline && (
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                    Offline
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => refreshConversations(sessionId)}
                  className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[10px] font-semibold text-forest-900 hover:bg-cream-200 border border-forest-900/10"
                  aria-label="Refresh chat history"
                >
                  <RotateCcw className="h-3 w-3" />
                  Refresh
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setConfirmDeleteId(null);
                    setHistoryOpen(false);
                  }}
                  className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-white text-forest-900 hover:bg-cream-200"
                  aria-label="Close Chat History panel"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            {historyError && (
              <div className="flex items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-[11px] text-amber-900">
                <span>{historyError}</span>
                <button
                  type="button"
                  onClick={() => refreshConversations(sessionId)}
                  className="shrink-0 font-bold underline hover:text-amber-950"
                >
                  Retry
                </button>
              </div>
            )}

            {historyLoading && conversations.length === 0 ? (
              <div className="flex items-center gap-2 text-xs text-forest-800/70 py-2">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Loading your conversations…
              </div>
            ) : conversations.length === 0 ? (
              <div className="text-xs text-forest-800/65 py-2 italic">
                No previous conversations yet. Your chats are automatically saved to your account.
              </div>
            ) : (
              <div className="max-h-64 overflow-y-auto pr-1 space-y-2">
                {['Today', 'Yesterday', 'Previous 7 Days', 'Earlier'].map((groupName) => {
                  const groupItems = conversations.filter((c) => (c.group || 'Earlier') === groupName);
                  if (!groupItems.length) return null;
                  return (
                    <div key={groupName} className="space-y-1.5">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-forest-700/70 px-1">
                        {groupName}
                      </div>
                      {groupItems.map((conv) => {
                        const isActive = conv.id === sessionId;
                        const isConfirming = confirmDeleteId === conv.id;
                        const isDeleting = deletingId === conv.id;
                        return (
                          <div
                            key={conv.id}
                            className={`flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-2xl border px-3 py-2.5 shadow-sm transition ${
                              isActive
                                ? 'border-forest-700/40 bg-limeaccent-400/15'
                                : 'border-forest-900/10 bg-white hover:border-forest-800/25'
                            }`}
                          >
                            <button
                              type="button"
                              onClick={() => openConversation(conv.id)}
                              className="min-w-0 flex-1 text-left space-y-0.5"
                            >
                              <div className="flex items-center gap-1.5">
                                <MessageSquare className="h-3.5 w-3.5 shrink-0 text-forest-700" />
                                <span className="truncate text-xs font-bold text-forest-950">
                                  {conv.title || 'Food Chat'}
                                </span>
                                {isActive && (
                                  <span className="shrink-0 rounded-full bg-forest-900 px-1.5 py-0.5 text-[9px] font-semibold text-limeaccent-300">
                                    Active
                                  </span>
                                )}
                              </div>
                              {conv.last_message_preview && (
                                <p className="truncate text-[11px] text-forest-800/75 pl-5">
                                  {conv.last_message_preview}
                                </p>
                              )}
                              <div className="text-[10px] text-forest-700/70 pl-5">
                                {new Date(conv.last_message_at || conv.updated_at).toLocaleString('en-IN', {
                                  day: '2-digit',
                                  month: 'short',
                                  hour: '2-digit',
                                  minute: '2-digit',
                                })}
                                {' • '}
                                {conv.message_count} message{conv.message_count === 1 ? '' : 's'}
                              </div>
                            </button>

                            <div className="flex shrink-0 items-center justify-end gap-1.5">
                              {isConfirming ? (
                                <>
                                  <button
                                    type="button"
                                    disabled={isDeleting}
                                    onClick={() => handleDeleteConversation(conv.id)}
                                    className="rounded-full bg-rose-600 px-2.5 py-1 text-[10px] font-bold text-white hover:bg-rose-700 disabled:opacity-60"
                                  >
                                    {isDeleting ? 'Deleting…' : 'Delete'}
                                  </button>
                                  <button
                                    type="button"
                                    disabled={isDeleting}
                                    onClick={() => setConfirmDeleteId(null)}
                                    className="rounded-full border border-forest-900/15 bg-white px-2.5 py-1 text-[10px] font-semibold text-forest-900 hover:bg-cream-200"
                                  >
                                    Cancel
                                  </button>
                                </>
                              ) : (
                                <>
                                  <button
                                    type="button"
                                    onClick={() => openConversation(conv.id)}
                                    className="rounded-full bg-forest-900 px-3 py-1 text-[10px] font-semibold text-cream-50 hover:bg-forest-800"
                                  >
                                    Open
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => setConfirmDeleteId(conv.id)}
                                    title="Delete conversation"
                                    aria-label={`Delete ${conv.title || 'conversation'}`}
                                    className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-rose-200 bg-white text-rose-700 hover:bg-rose-50"
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                  </button>
                                </>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* Message Stream (ONLY this region scrolls) */}
        <div className="flex-1 min-h-0 overflow-y-auto px-4 py-3 space-y-3">
          {messages.map((m, idx) => {
            const msgId = m.id || `msg_${idx}`;
            const isUser = m.role === 'user';
            const isSpeaking = speakingId === msgId;
            const myReaction = reactions[msgId];

            return (
              <div key={msgId} className="space-y-4">
                <div className={`group/msg flex gap-2.5 ${isUser ? 'justify-end' : 'justify-start'}`}>
                  {!isUser && (
                    <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-forest-800 text-limeaccent-400">
                      <Sparkles className="h-4 w-4" />
                    </div>
                  )}

                  <div className={`max-w-[88%] space-y-2 ${isUser ? 'flex flex-col items-end' : 'flex flex-col items-start'}`}>
                    <div className="relative">
                      <div
                        className={`rounded-2xl px-4 py-3 text-sm leading-relaxed shadow-sm ${
                          isUser
                            ? 'bg-forest-800 text-cream-50 rounded-tr-sm'
                            : m.isError
                            ? 'bg-rose-50 text-rose-900 border border-rose-200 rounded-tl-sm'
                            : 'bg-white text-forest-950 border border-forest-900/10 rounded-tl-sm'
                        }`}
                      >
                        {m.text ? renderBoldText(m.text) : (
                          <span className="inline-flex items-center gap-1.5 text-xs text-forest-700">
                            <Loader2 className="h-3.5 w-3.5 animate-spin" /> {m.statusMessage || 'Thinking…'}
                          </span>
                        )}
                        {(() => {
                          const badge = responseModeBadge(m);
                          return badge ? (
                            <div className="mt-2 flex items-center gap-1.5 border-t border-forest-900/5 pt-1.5">
                              <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[9px] font-semibold tracking-wide ${badge.cls}`}>
                                {badge.label}
                              </span>
                            </div>
                          ) : null;
                        })()}
                      </div>

                      {/* Message Hover / Focus Action Toolbar (accessible on mobile without overlapping text) */}
                      {m.text && !m.streaming && (
                        <div
                          className={`mt-1 flex items-center gap-1 transition-opacity duration-150 ${
                            isUser ? 'justify-end' : 'justify-start'
                          } opacity-100 sm:opacity-0 sm:group-hover/msg:opacity-100 sm:focus-within:opacity-100`}
                        >
                          <div className="inline-flex items-center gap-0.5 rounded-full border border-forest-900/10 bg-cream-50/95 px-1.5 py-0.5 shadow-sm backdrop-blur-sm">
                            <button
                              type="button"
                              onClick={() => handleCopyMessage(msgId, m.text)}
                              title="Copy message"
                              className="inline-flex items-center gap-1 rounded-full px-2 py-1 text-[10px] font-medium text-forest-800 hover:bg-cream-200 transition"
                            >
                              {copiedId === msgId ? (
                                <>
                                  <Check className="h-3 w-3 text-emerald-700" />
                                  <span className="text-emerald-700">Copied</span>
                                </>
                              ) : (
                                <>
                                  <Copy className="h-3 w-3" />
                                  <span className="sr-only sm:not-sr-only">Copy</span>
                                </>
                              )}
                            </button>

                            <button
                              type="button"
                              onClick={() => speakMessage(msgId, m.text, m.detectedLanguage)}
                              title={isSpeaking ? 'Stop speaking' : 'Speak message'}
                              className={`inline-flex items-center gap-1 rounded-full px-2 py-1 text-[10px] font-medium transition ${
                                isSpeaking
                                  ? 'bg-limeaccent-400/50 text-forest-950'
                                  : 'text-forest-800 hover:bg-cream-200'
                              }`}
                            >
                              {isSpeaking ? <Square className="h-2.5 w-2.5 fill-current" /> : <Play className="h-2.5 w-2.5" />}
                              <span className="sr-only sm:not-sr-only">{isSpeaking ? 'Stop' : 'Speak'}</span>
                            </button>

                            {!isUser && !m.isGreeting && (
                              <button
                                type="button"
                                onClick={() => {
                                  const plain = (m.text || '').replace(/\*\*/g, '');
                                  if (navigator.share) {
                                    navigator.share({ title: 'Twiggy Genie', text: plain }).catch(() => {});
                                  } else {
                                    handleCopyMessage(msgId, m.text);
                                  }
                                }}
                                title="Share response"
                                className="inline-flex items-center gap-1 rounded-full px-2 py-1 text-[10px] font-medium text-forest-800 hover:bg-cream-200 transition"
                              >
                                <Share2 className="h-3 w-3" />
                                <span className="sr-only sm:not-sr-only">Share</span>
                              </button>
                            )}

                            {m.isError && m.retryPrompt && (
                              <button
                                type="button"
                                onClick={() => sendMessage(m.retryPrompt)}
                                title="Retry question"
                                className="inline-flex items-center gap-1 rounded-full px-2 py-1 text-[10px] font-semibold text-rose-800 hover:bg-rose-100 transition"
                              >
                                <RotateCcw className="h-3 w-3" />
                                <span>Retry</span>
                              </button>
                            )}

                            {!isUser && !m.isGreeting && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => handleReaction({ ...m, id: msgId }, 'up')}
                                  title="Helpful response"
                                  aria-label="Thumbs up"
                                  className={`rounded-full p-1 transition ${
                                    myReaction === 'up'
                                      ? 'bg-emerald-100 text-emerald-800'
                                      : 'text-forest-800/75 hover:bg-cream-200'
                                  }`}
                                >
                                  <ThumbsUp className="h-3 w-3" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleReaction({ ...m, id: msgId }, 'down')}
                                  title="Not helpful"
                                  aria-label="Thumbs down"
                                  className={`rounded-full p-1 transition ${
                                    myReaction === 'down'
                                      ? 'bg-rose-100 text-rose-800'
                                      : 'text-forest-800/75 hover:bg-cream-200'
                                  }`}
                                >
                                  <ThumbsDown className="h-3 w-3" />
                                </button>
                              </>
                            )}
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Customer-friendly Pills (internal MCP/intent/LLM/fallback traces hidden unless VITE_SHOW_DEV_TRACE=true) */}
                    {(m.weather?.available ||
                      (m.detectedLanguage && m.detectedLanguage !== 'en-IN') ||
                      m.safetyFlags?.includes('allergen_conflict_detected') ||
                      m.safetyFlags?.includes('high_value_confirmation_required') ||
                      (SHOW_DEV_TRACE && (m.trace || m.toolCalls?.length > 0 || m.llmMode))) && (
                      <div className="flex flex-wrap gap-1.5">
                        {SHOW_DEV_TRACE && m.trace?.intent && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-forest-900/10 px-2.5 py-0.5 text-[10px] font-semibold text-forest-900">
                            intent: {m.trace.intent}
                          </span>
                        )}
                        {m.weather?.available && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-[10px] font-semibold text-sky-900">
                            <CloudSun className="h-3 w-3" />
                            {m.weather.city}: {m.weather.temperature_c}°C • {m.weather.condition}
                          </span>
                        )}
                        {m.detectedLanguage && m.detectedLanguage !== 'en-IN' && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2.5 py-0.5 text-[10px] font-semibold text-indigo-900">
                            <Globe className="h-2.5 w-2.5" /> {langLabel(m.detectedLanguage)}
                          </span>
                        )}
                        {SHOW_DEV_TRACE && m.llmMode && (
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${
                              m.llmMode.startsWith('groq:') || m.llmMode.startsWith('gemini:')
                                ? 'bg-limeaccent-400/35 text-forest-950'
                                : 'bg-cream-200 text-forest-800'
                            }`}
                          >
                            <Sparkles className="h-2.5 w-2.5" /> {m.llmMode}
                            {m.trace?.duration_ms ? ` • ${Math.round(m.trace.duration_ms)}ms` : ''}
                          </span>
                        )}
                        {SHOW_DEV_TRACE && m.trace?.fallback_used && m.trace?.fallback_reason && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-semibold text-amber-900">
                            fallback: {m.trace.fallback_reason}
                          </span>
                        )}
                        {SHOW_DEV_TRACE && m.toolCalls?.map((tc, tIdx) => (
                          <span
                            key={tIdx}
                            className="inline-flex items-center gap-1 rounded-full bg-forest-800/10 px-2.5 py-0.5 text-[10px] font-semibold text-forest-800"
                          >
                            <Wrench className="h-2.5 w-2.5" /> MCP: {tc.tool}
                          </span>
                        ))}
                        {m.safetyFlags?.includes('prompt_injection_neutralized') && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-[10px] font-semibold text-emerald-900">
                            <ShieldCheck className="h-3 w-3" /> Safe Data Filter
                          </span>
                        )}
                        {m.safetyFlags?.includes('allergen_conflict_detected') && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-semibold text-amber-900">
                            <AlertTriangle className="h-3 w-3" /> Allergen Guard
                          </span>
                        )}
                        {m.safetyFlags?.includes('high_value_confirmation_required') && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-0.5 text-[10px] font-semibold text-rose-900">
                            <AlertTriangle className="h-3 w-3" /> High-Value &gt; ₹2,000 Gate
                          </span>
                        )}
                      </div>
                    )}

                    {m.restaurants?.length > 0 && (
                      <RestaurantsPagedGrid restaurants={m.restaurants} onOpenMenu={onOpenMenu} />
                    )}

                    {m.recommendations?.length > 0 && (
                      <div className="grid w-full gap-2.5 sm:grid-cols-2">
                        {m.recommendations.slice(0, 4).map((d) => (
                          <DishCard
                            key={d.id}
                            dish={d}
                            onAddToCart={onAddToCart}
                            onOpenDish={onOpenDish}
                            isRepeatSaved={repeatIds?.has(d.id)}
                            repeatBusy={repeatBusyId === d.id}
                            onToggleRepeat={onToggleRepeat}
                            compact
                          />
                        ))}
                      </div>
                    )}

                    {m.orderPreview && (
                      <div className="w-full rounded-2xl border-2 border-forest-800/25 bg-cream-50 p-4 space-y-3 shadow-card">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-display font-bold text-forest-950">
                            Confirm Order • {m.orderPreview.restaurant_name}
                          </span>
                          <span className="rounded-full bg-limeaccent-400/35 px-2.5 py-0.5 text-xs font-bold text-forest-950">
                            ₹{m.orderPreview.total_amount.toFixed(2)}
                          </span>
                        </div>
                        <div className="text-[11px] text-forest-800/80">
                          Customer: <strong>{m.orderPreview.customer_name || user?.name}</strong> • ID:{' '}
                          <code className="font-mono">{m.orderPreview.confirmation_id || m.orderPreview.confirmation_token}</code>
                        </div>
                        <div className="text-xs text-forest-800/80 space-y-1.5">
                          {m.orderPreview.items.map((it) => (
                            <div key={it.dish_id} className="space-y-1">
                              <div className="flex items-center justify-between gap-2">
                                <div className="flex items-center gap-2 min-w-0">
                                  <DishImage
                                    src={it.image_url}
                                    alt={it.dish_name}
                                    className="h-9 w-9 shrink-0 rounded-lg border border-forest-900/10"
                                  />
                                  <div className="min-w-0">
                                    <span className="block truncate">{it.quantity}× {it.dish_name}</span>
                                    <AllergenStatusBadge
                                      status={it.safety_status}
                                      label={it.safety_label}
                                      allergens={it.allergens}
                                      className="mt-0.5"
                                    />
                                  </div>
                                </div>
                                <span className="shrink-0 font-semibold">₹{it.line_total.toFixed(2)}</span>
                              </div>
                              <CrossContactBadge status={it.cross_contact_status} info={it.cross_contact_info} />
                              {it.safety_warning && (
                                <p className={`text-[10px] ${it.safety_status === 'conflict' ? 'text-rose-800 font-semibold' : 'text-amber-800'}`}>
                                  {it.safety_warning}
                                </p>
                              )}
                            </div>
                          ))}
                          <div className="border-t border-forest-900/10 pt-1.5 flex justify-between">
                            <span>GST + Delivery</span>
                            <span>₹{(m.orderPreview.tax_amount + m.orderPreview.delivery_fee).toFixed(2)}</span>
                          </div>
                        </div>
                        {m.orderPreview.high_value_confirmation_required && (
                          <label className="flex items-start gap-2 rounded-xl bg-rose-50 p-2.5 text-xs text-rose-900">
                            <input
                              type="checkbox"
                              checked={highValAck}
                              onChange={(e) => setHighValAck(e.target.checked)}
                              className="mt-0.5"
                            />
                            <span>
                              I explicitly confirm placing this high-value order exceeding ₹{m.orderPreview.high_value_threshold}.
                            </span>
                          </label>
                        )}
                        <button
                          onClick={() => handleConfirmPreview(m.orderPreview)}
                          disabled={
                            loading ||
                            m.orderPreview.items?.some((it) => it.safety_blocked || it.safety_status === 'conflict') ||
                            (m.orderPreview.high_value_confirmation_required && !highValAck)
                          }
                          className="btn-primary w-full disabled:opacity-45 disabled:cursor-not-allowed"
                        >
                          <CheckCircle2 className="h-4 w-4" />
                          {m.orderPreview.items?.some((it) => it.safety_blocked || it.safety_status === 'conflict')
                            ? 'Resolve Allergen Block First'
                            : `Confirm & Place Order (₹${m.orderPreview.total_amount.toFixed(2)})`}
                        </button>
                      </div>
                    )}

                    {m.order && (
                      <div className="w-full max-w-md rounded-2xl border border-emerald-200 bg-emerald-50/90 p-3 shadow-sm flex items-center justify-between gap-3">
                        <div className="min-w-0">
                          <div className="text-xs font-bold text-emerald-950 truncate">
                            Order {m.order.id} • {m.order.status.replace(/_/g, ' ')}
                          </div>
                          <div className="text-[11px] text-emerald-900/80">
                            {m.order.restaurant_name} • ₹{Number(m.order.total_amount || 0).toFixed(2)} • ETA ~{m.order.eta_minutes}m
                          </div>
                        </div>
                        <button
                          onClick={onGoToOrders}
                          className="shrink-0 rounded-full bg-emerald-800 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-emerald-900 transition"
                        >
                          Track →
                        </button>
                      </div>
                    )}

                    {m.groupSummary?.groups?.length > 0 && (
                      <div className="w-full rounded-2xl border border-forest-900/12 bg-cream-50/90 p-3 space-y-2 shadow-sm">
                        <div className="flex items-center justify-between gap-2 text-[11px] font-bold text-forest-950">
                          <span className="inline-flex items-center gap-1.5">
                            <UsersRound className="h-3.5 w-3.5 text-forest-700" />
                            Group Food Share Summary
                          </span>
                          <span className="rounded-full bg-forest-800/10 px-2 py-0.5 text-[10px] text-forest-900">
                            {m.groupSummary.active_groups} active / {m.groupSummary.total_groups} total
                          </span>
                        </div>
                        <div className="grid gap-1.5 sm:grid-cols-2">
                          {m.groupSummary.groups.map((g) => (
                            <div key={g.id} className="rounded-xl border border-forest-900/10 bg-white px-2.5 py-2 text-[11px]">
                              <div className="flex items-center justify-between gap-1 font-semibold text-forest-950">
                                <span className="truncate">{g.name}</span>
                                <span className="shrink-0 text-[9px] uppercase rounded-full bg-limeaccent-400/35 px-1.5 py-0.5 text-forest-950">
                                  {g.status}
                                </span>
                              </div>
                              <div className="text-[10px] text-forest-800/75 truncate">
                                {g.restaurant_name} • {g.participant_count}/{g.max_participants} members • ₹{Number(g.food_subtotal || 0).toFixed(0)}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {m.cart?.items?.length > 0 && !m.orderPreview && m.intent === 'view_cart' && (
                      <div className="w-full max-w-md rounded-2xl border border-forest-900/12 bg-cream-50/90 p-3 space-y-1.5 shadow-sm">
                        <div className="flex items-center justify-between text-[11px] font-bold text-forest-950">
                          <span className="inline-flex items-center gap-1.5">
                            <ShoppingBag className="h-3.5 w-3.5 text-forest-700" />
                            Cart Summary ({m.cart.item_count} item{m.cart.item_count === 1 ? '' : 's'})
                          </span>
                          <span>₹{Number(m.cart.total_amount || 0).toFixed(2)}</span>
                        </div>
                        <div className="text-[10px] text-forest-800/80">
                          {m.cart.restaurant_name} • Subtotal ₹{Number(m.cart.subtotal || 0).toFixed(2)} + GST ₹{Number(m.cart.tax_amount || 0).toFixed(2)}
                        </div>
                      </div>
                    )}

                    {m.sources?.length > 0 && (
                      <div className="w-full flex flex-wrap items-center gap-1.5 pt-0.5">
                        <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-forest-800/70">
                          <BookOpen className="h-3 w-3" /> Sources:
                        </span>
                        {m.sources.map((src, sIdx) => (
                          <span
                            key={`${src.doc_id}_${sIdx}`}
                            title={src.snippet || src.title}
                            className="inline-flex items-center gap-1 rounded-full border border-forest-900/12 bg-cream-100 px-2 py-0.5 text-[10px] font-medium text-forest-900"
                          >
                            {src.title}
                            <span className="text-forest-700/70">v{src.version} • {Math.round((src.score || 0) * 100)}%</span>
                          </span>
                        ))}
                      </div>
                    )}

                    {m.navigateTo && onNavigate && !m.order && (
                      <button
                        type="button"
                        onClick={() => onNavigate(m.navigateTo, m.navigateSection)}
                        className="inline-flex items-center gap-1.5 rounded-full border border-forest-900/15 bg-forest-900 px-3.5 py-1.5 text-xs font-semibold text-limeaccent-300 shadow-sm hover:bg-forest-800 transition"
                      >
                        <Compass className="h-3.5 w-3.5" />
                        Open{' '}
                        {m.navigateSection
                          ? m.navigateSection === 'security'
                            ? 'Security'
                            : m.navigateSection === 'account'
                            ? 'My Account'
                            : 'Preferences'
                          : ({
                              home: 'Home',
                              discover: 'Discover',
                              groups: 'Group Food Share',
                              recommendations: 'For You',
                              repeat: 'Repeat Foods',
                              cart: 'Cart',
                              orders: 'Track Orders',
                              profile: 'Profile',
                            }[m.navigateTo] || m.navigateTo)}{' '}
                        →
                      </button>
                    )}
                  </div>

                  {isUser && (
                    <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-cream-200 text-forest-800">
                      <User className="h-4 w-4" />
                    </div>
                  )}
                </div>

                {/* Exactly THREE main AI suggestions inside the chat area, right below the welcome message */}
                {idx === 0 && showWelcomeSuggestions && (
                  <div className="grid gap-2.5 pl-0 sm:pl-10 grid-cols-1 sm:grid-cols-3">
                    {MAIN_SUGGESTIONS.map(({ id, title, prompt, icon: Icon }) => (
                      <button
                        key={id}
                        type="button"
                        onClick={() => sendMessage(prompt)}
                        className="group flex flex-col items-start gap-1.5 rounded-2xl border border-forest-900/12 bg-white/90 p-3.5 text-left shadow-card transition hover:-translate-y-0.5 hover:border-forest-800/35 hover:bg-limeaccent-400/15 hover:shadow-lift"
                      >
                        <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-forest-800 text-limeaccent-400 transition group-hover:scale-105">
                          <Icon className="h-4 w-4" />
                        </div>
                        <div className="text-xs font-bold text-forest-950">{title}</div>
                        <p className="text-[11px] leading-snug text-forest-800/75">{prompt}</p>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}

          {SHOW_DEV_TRACE && loading && liveTrace.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pl-10">
              {liveTrace.map((step, i) => (
                <span key={i} className="inline-flex items-center gap-1 rounded-full bg-forest-800/10 px-2.5 py-0.5 text-[10px] font-medium text-forest-800">
                  <Wrench className="h-2.5 w-2.5" /> {step}
                </span>
              ))}
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Input Composer (fixed at bottom inside panel, solid white bg, subtle top border, multiline) */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage(input);
          }}
          className="shrink-0 border-t border-forest-900/10 bg-white px-3.5 py-2.5 space-y-2"
        >
          {/* Voice status / transcription metadata */}
          {recording && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-900">
              <div className="flex items-center gap-2 font-semibold">
                <span className="h-2.5 w-2.5 rounded-full bg-rose-600 animate-pulse" />
                Recording… {formatDuration(recordingSeconds)}
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={cancelVoiceRecording}
                  className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11px] font-semibold text-forest-900 border border-forest-900/15 hover:bg-cream-200"
                >
                  <X className="h-3 w-3" /> Cancel
                </button>
                <button
                  type="button"
                  onClick={stopVoiceRecording}
                  className="inline-flex items-center gap-1 rounded-full bg-rose-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-rose-700"
                >
                  <Square className="h-2.5 w-2.5 fill-current" /> Stop &amp; Transcribe
                </button>
              </div>
            </div>
          )}

          {transcribing && (
            <div className="flex items-center gap-2 rounded-2xl bg-forest-800/10 px-3.5 py-2 text-xs font-medium text-forest-900">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              {voiceNote || 'Transcribing your voice…'}
            </div>
          )}

          {!recording && !transcribing && (voiceNote || transcriptMeta) && (
            <div className="flex flex-wrap items-center gap-2 px-2 text-[11px] font-medium text-forest-800">
              {transcriptMeta && (
                <span className="inline-flex items-center gap-1 rounded-full bg-limeaccent-400/35 px-2.5 py-0.5 text-[10px] font-semibold text-forest-950">
                  <Mic className="h-2.5 w-2.5" />
                  {transcriptMeta.provider} • {langLabel(transcriptMeta.detectedLanguage)}
                </span>
              )}
              {voiceNote && <span>{voiceNote}</span>}
            </div>
          )}

          {voiceError && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-amber-200 bg-amber-50 px-3 py-1.5 text-[11px] text-amber-900">
              <span className="flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                {voiceError}
              </span>
              {(window.SpeechRecognition || window.webkitSpeechRecognition) && !recording && (
                <button
                  type="button"
                  onClick={startBrowserSpeechFallback}
                  className="font-semibold underline hover:text-forest-950"
                >
                  Try browser mic
                </button>
              )}
            </div>
          )}

          <div className="flex items-end gap-2">
            <button
              type="button"
              onClick={recording ? stopVoiceRecording : startVoiceRecording}
              disabled={transcribing || loading}
              title={recording ? 'Stop recording & transcribe' : 'Record voice message (auto-detect language)'}
              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border transition disabled:opacity-50 ${
                recording
                  ? 'animate-pulse bg-rose-600 border-rose-600 text-white'
                  : 'bg-cream-50 border-forest-900/15 text-forest-800 hover:bg-limeaccent-400/25'
              }`}
            >
              {recording ? <Square className="h-3.5 w-3.5 fill-current" /> : <Mic className="h-4 w-4" />}
            </button>
            <textarea
              ref={inputRef}
              rows={1}
              value={input}
              onChange={(e) => {
                setInput(e.target.value);
                e.target.style.height = 'auto';
                e.target.style.height = `${Math.min(e.target.scrollHeight, 96)}px`;
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  sendMessage(input);
                  e.currentTarget.style.height = 'auto';
                }
              }}
              placeholder="Ask in any language — English, Tamil, Malayalam, Hindi, Kannada, French, Italian…"
              className="flex-1 min-h-[40px] max-h-24 resize-none rounded-2xl border border-forest-900/15 bg-cream-50/70 px-4 py-2 text-sm leading-snug text-forest-950 outline-none focus:border-forest-800 focus:bg-white focus:ring-2 focus:ring-limeaccent-400/50"
            />
            <button type="submit" disabled={loading || transcribing || !input.trim()} className="btn-primary h-10 shrink-0 px-4 sm:px-5">
              <Send className="h-4 w-4" />
              <span className="hidden sm:inline">Send</span>
            </button>
          </div>
        </form>
      </div>

      {/* Right Sidebar: Live Cart Panel (scrolls ONLY inside items list) */}
      <div className="lg:col-span-4 lg:h-full lg:min-h-0 flex flex-col">
        <div className="glass-panel rounded-3xl p-4 flex flex-col lg:h-full lg:min-h-0 overflow-hidden gap-2.5">
          <div className="shrink-0 flex items-center justify-between">
            <h3 className="font-display text-base font-bold text-forest-950 flex items-center gap-2">
              <ShoppingBag className="h-4 w-4 text-forest-800" /> Live Cart Panel
            </h3>
            <span className="rounded-full bg-forest-800/10 px-2.5 py-0.5 text-xs font-semibold text-forest-800">
              {cart?.item_count || 0} item(s)
            </span>
          </div>
          <div className="shrink-0 rounded-xl bg-cream-100 px-3 py-1.5 text-[11px] text-forest-900 truncate">
            <span className="font-semibold">Customer:</span> {cart?.customer_name || user?.name || 'Guest'} • {user?.city}
          </div>
          {cart?.items?.length ? (
            <div className="flex flex-col flex-1 min-h-0 gap-2.5 text-xs">
              <p className="shrink-0 font-semibold text-forest-800 truncate">{cart.restaurant_name}</p>
              <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-1">
              {cart.items.map((item) => (
                <div
                  key={item.dish_id}
                  className="flex items-center justify-between gap-2 rounded-2xl bg-white/85 px-2.5 py-1.5 border border-forest-900/5"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <DishImage
                      src={item.image_url}
                      alt={item.dish_name}
                      className="h-9 w-9 shrink-0 rounded-xl border border-forest-900/10"
                    />
                    <div className="min-w-0">
                      <div className="font-semibold text-forest-950 truncate">{item.dish_name}</div>
                      <div className="text-[10px] text-forest-800/65">₹{item.unit_price.toFixed(0)} each</div>
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      onClick={() =>
                        item.quantity <= 1
                          ? handleCartInlineMutate({ action: 'remove', dish_id: item.dish_id })
                          : handleCartInlineMutate({ action: 'update', dish_id: item.dish_id, quantity: item.quantity - 1 })
                      }
                      className="flex h-6 w-6 items-center justify-center rounded-full bg-cream-200 hover:bg-forest-800 hover:text-cream-50 transition"
                    >
                      <Minus className="h-3 w-3" />
                    </button>
                    <span className="w-4 text-center font-bold">{item.quantity}</span>
                    <button
                      onClick={() => handleCartInlineMutate({ action: 'update', dish_id: item.dish_id, quantity: item.quantity + 1 })}
                      className="flex h-6 w-6 items-center justify-center rounded-full bg-cream-200 hover:bg-forest-800 hover:text-cream-50 transition"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              ))}
              </div>
              <div className="shrink-0 space-y-1.5 border-t border-forest-900/10 pt-2 text-[11px] text-forest-800/80">
                <div className="flex justify-between"><span>Subtotal</span><span>₹{cart.subtotal.toFixed(2)}</span></div>
                <div className="flex justify-between"><span>GST (5%)</span><span>₹{cart.tax_amount.toFixed(2)}</span></div>
                <div className="flex justify-between"><span>Delivery Fee</span><span>{cart.delivery_fee === 0 ? 'FREE' : `₹${cart.delivery_fee.toFixed(2)}`}</span></div>
                <div className="flex justify-between font-bold text-forest-950 text-sm pt-0.5">
                  <span>Est. Total</span>
                  <span>₹{cart.total_amount.toFixed(2)}</span>
                </div>
                <div className="flex gap-2 pt-1">
                  <button
                    onClick={() => handleCartInlineMutate({ action: 'clear' })}
                    className="btn-ghost text-xs py-1.5 px-3"
                  >
                    Clear
                  </button>
                  <button
                    onClick={() => sendMessage('Preview my order')}
                    className="btn-accent flex-1 text-xs py-1.5"
                  >
                    Preview Order
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <p className="text-xs text-forest-800/70 leading-relaxed">
              Your cart is empty. Ask Genie in any language or click <strong>Add to Cart</strong> on a dish card.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
