import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  Bell,
  Bot,
  CheckCircle2,
  Clock,
  Lock,
  LogOut,
  Minus,
  PackageCheck,
  Plus,
  QrCode,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  ShieldAlert,
  ShoppingBag,
  Sparkles,
  Trash2,
  Unlock,
  UserPlus,
  UsersRound,
  Wallet,
  X,
} from 'lucide-react';
import { groupApi, restaurantApi } from '../api/client';
import DishImage from '../components/DishImage';
import GroupQrShareModal from '../components/GroupQrShareModal';

const STATUS_STYLES = {
  OPEN: 'bg-emerald-100 text-emerald-800',
  CREATED: 'bg-emerald-100 text-emerald-800',
  CLOSING_SOON: 'bg-amber-100 text-amber-800',
  LOCKED: 'bg-slate-200 text-slate-800',
  CHECKOUT_PENDING: 'bg-amber-100 text-amber-900',
  PLACED: 'bg-limeaccent-200 text-forest-950',
  PREPARING: 'bg-sky-100 text-sky-900',
  OUT_FOR_DELIVERY: 'bg-indigo-100 text-indigo-900',
  DELIVERED: 'bg-forest-800 text-limeaccent-300',
  CANCELLED: 'bg-rose-100 text-rose-800',
  EXPIRED: 'bg-rose-100 text-rose-800',
};

const AI_QUICK_PROMPTS = [
  'Suggest food for five people under ₹1,000.',
  'Find vegetarian options for everyone.',
  'Recommend a balanced meal for our group.',
  'Find dishes with low spice.',
  'One participant has a peanut allergy. Find suitable options.',
];

function formatCountdown(isoDeadline) {
  if (!isoDeadline) return '';
  const diff = new Date(isoDeadline).getTime() - Date.now();
  if (diff <= 0) return 'Deadline passed';
  const mins = Math.floor(diff / 60000);
  const hrs = Math.floor(mins / 60);
  const days = Math.floor(hrs / 24);
  if (days > 0) return `${days}d ${hrs % 24}h left`;
  if (hrs > 0) return `${hrs}h ${mins % 60}m left`;
  return `${Math.max(1, mins)}m left`;
}

function defaultDeadlineValue() {
  const d = new Date(Date.now() + 2 * 60 * 60 * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function GroupFoodSharePage({ user, onToast, onOpenOrders }) {
  // Dashboard state
  const [dashboard, setDashboard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Selected group detail state
  const [activeGroupId, setActiveGroupId] = useState(() => {
    try {
      const m = window.location.pathname.match(/^\/group-food-share\/([a-zA-Z0-9_-]+)/);
      return m ? m[1] : null;
    } catch {
      return null;
    }
  });
  const [group, setGroup] = useState(null);
  const [groupLoading, setGroupLoading] = useState(false);
  const [groupTab, setGroupTab] = useState('menu'); // menu | cart | participants | ai | host
  const [menuData, setMenuData] = useState({ dishes: [] });
  const [menuSearch, setMenuSearch] = useState('');
  const [menuDiet, setMenuDiet] = useState('');
  const [menuLoading, setMenuLoading] = useState(false);
  const [activity, setActivity] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [busy, setBusy] = useState(false);

  // Modals
  const [showCreate, setShowCreate] = useState(false);
  const [showJoin, setShowJoin] = useState(false);
  const [shareInfo, setShareInfo] = useState(null); // { groupName, restaurantName, inviteCode, inviteCodeHint }
  const [latestInviteCode, setLatestInviteCode] = useState('');
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [showCheckoutModal, setShowCheckoutModal] = useState(false);
  const [checkoutAddress, setCheckoutAddress] = useState('');

  // Create form
  const [restOptions, setRestOptions] = useState([]);
  const [restSearch, setRestSearch] = useState('');
  const [restLoading, setRestLoading] = useState(false);
  const [cName, setCName] = useState('');
  const [cDesc, setCDesc] = useState('');
  const [cRestId, setCRestId] = useState('');
  const [cDeadline, setCDeadline] = useState(defaultDeadlineValue);
  const [cMax, setCMax] = useState(10);
  const [cFulfill, setCFulfill] = useState('delivery');
  const [cBudget, setCBudget] = useState('');
  const [cHardBudget, setCHardBudget] = useState(false);
  const [cMinOrder, setCMinOrder] = useState('');
  const [cSplit, setCSplit] = useState('individual');
  const [cErr, setCErr] = useState('');

  // Join form
  const [joinCode, setJoinCode] = useState('');
  const [invitePreview, setInvitePreview] = useState(null);
  const [joinErr, setJoinErr] = useState('');
  const [joinBusy, setJoinBusy] = useState(false);

  // AI group panel
  const [aiPrompt, setAiPrompt] = useState('');
  const [aiBusy, setAiBusy] = useState(false);
  const [aiResult, setAiResult] = useState(null);
  const [itemNoteDrafts, setItemNoteDrafts] = useState({});

  // Countdown tick
  const [, setTick] = useState(0);
  const activeGroupRef = useRef(activeGroupId);
  activeGroupRef.current = activeGroupId;

  const notify = (msg, tone = 'success') => onToast?.(msg, tone);

  const loadDashboard = async () => {
    setLoading(true);
    setError('');
    try {
      const data = await groupApi.list();
      setDashboard(data);
    } catch (err) {
      setError(err.response?.data?.detail || 'Could not load Group Food Share dashboard.');
    } finally {
      setLoading(false);
    }
  };

  const loadGroup = async (gid, silent = false) => {
    if (!gid) return;
    if (!silent) setGroupLoading(true);
    try {
      const detail = await groupApi.get(gid);
      setGroup(detail);
      setCheckoutAddress((prev) => prev || detail.delivery_address || user?.address || '');
      if (!silent) {
        const [act, ntf] = await Promise.all([
          groupApi.activity(gid).catch(() => ({ activity: [] })),
          groupApi.notifications(gid, false).catch(() => ({ notifications: [] })),
        ]);
        setActivity(act.activity || []);
        setNotifications(ntf.notifications || []);
      }
    } catch (err) {
      if (!silent) {
        notify(err.response?.data?.detail || 'Could not open group.', 'error');
        setActiveGroupId(null);
        setGroup(null);
      }
    } finally {
      if (!silent) setGroupLoading(false);
    }
  };

  const loadGroupMenu = async (gid, qVal = menuSearch, dietVal = menuDiet) => {
    if (!gid) return;
    setMenuLoading(true);
    try {
      const data = await groupApi.menu(gid, {
        q: qVal || undefined,
        diet: dietVal || undefined,
      });
      setMenuData(data);
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not load restaurant menu.', 'error');
    } finally {
      setMenuLoading(false);
    }
  };

  // Initial dashboard load + auto-detect `?invite=CODE` URL
  useEffect(() => {
    loadDashboard();
    try {
      const sp = new URLSearchParams(window.location.search);
      const code = sp.get('invite');
      if (code) {
        setJoinCode(code.toUpperCase());
        setShowJoin(true);
        handlePreviewInvite(code.toUpperCase());
      }
    } catch {
      /* ignore */
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Load selected group + menu + sync URL
  useEffect(() => {
    if (activeGroupId) {
      try {
        window.history.replaceState({}, '', `/group-food-share/${activeGroupId}`);
      } catch {
        /* ignore */
      }
      loadGroup(activeGroupId, false);
      loadGroupMenu(activeGroupId, '', '');
      setMenuSearch('');
      setMenuDiet('');
      setAiResult(null);
    } else {
      try {
        const sp = new URLSearchParams(window.location.search);
        if (!sp.get('invite')) {
          window.history.replaceState({}, '', '/group-food-share');
        }
      } catch {
        /* ignore */
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeGroupId]);

  // Lightweight Vercel-friendly polling (8s) while group is open & tab visible
  useEffect(() => {
    if (!activeGroupId || !group) return;
    const stopStatuses = new Set(['DELIVERED', 'CANCELLED', 'EXPIRED']);
    if (stopStatuses.has(group.status)) return;
    const iv = setInterval(() => {
      if (document.hidden || !activeGroupRef.current) return;
      loadGroup(activeGroupRef.current, true);
    }, 8000);
    return () => clearInterval(iv);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeGroupId, group?.status]);

  // Countdown tick every 30s
  useEffect(() => {
    const t = setInterval(() => setTick((n) => n + 1), 30000);
    return () => clearInterval(t);
  }, []);

  // Load open restaurants when Create modal opens
  useEffect(() => {
    if (!showCreate || restOptions.length > 0) return;
    setRestLoading(true);
    restaurantApi
      .search({ only_open: true, limit: 120 })
      .then((list) => {
        setRestOptions(list || []);
        if (list?.[0]?.id && !cRestId) setCRestId(list[0].id);
      })
      .catch(() => notify('Could not load restaurants.', 'error'))
      .finally(() => setRestLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showCreate]);

  const filteredRestaurants = useMemo(() => {
    const q = restSearch.trim().toLowerCase();
    if (!q) return restOptions;
    return restOptions.filter(
      (r) =>
        r.name.toLowerCase().includes(q) ||
        r.cuisine.toLowerCase().includes(q) ||
        r.city.toLowerCase().includes(q)
    );
  }, [restOptions, restSearch]);

  const myParticipant = useMemo(
    () => (group?.cart?.participants || []).find((p) => p.is_me) || null,
    [group]
  );
  const canEditItems = Boolean(
    group && ['CREATED', 'OPEN', 'CLOSING_SOON'].includes(group.status)
  );

  // ---------- Handlers ----------
  const handleCreateGroup = async (e) => {
    e.preventDefault();
    setCErr('');
    if (!cName.trim() || cName.trim().length < 2) {
      setCErr('Please enter a group name (at least 2 characters).');
      return;
    }
    if (!cRestId) {
      setCErr('Please select an open restaurant.');
      return;
    }
    const dlIso = new Date(cDeadline).toISOString();
    setBusy(true);
    try {
      const created = await groupApi.create({
        name: cName.trim(),
        description: cDesc.trim() || undefined,
        restaurant_id: cRestId,
        order_deadline: dlIso,
        max_participants: Number(cMax) || 10,
        fulfillment_type: cFulfill,
        budget: cBudget ? Number(cBudget) : undefined,
        hard_budget_limit: Boolean(cHardBudget),
        min_order_amount: cMinOrder ? Number(cMinOrder) : undefined,
        split_method: cSplit,
      });
      setShowCreate(false);
      setCName('');
      setCDesc('');
      setCBudget('');
      setCMinOrder('');
      setLatestInviteCode(created.invite_code || '');
      setGroup(created);
      setActiveGroupId(created.id);
      setShareInfo({
        groupName: created.name,
        restaurantName: created.restaurant?.name || '',
        inviteCode: created.invite_code || '',
        inviteCodeHint: created.invite_code_hint || '',
      });
      notify(`Created group "${created.name}"!`);
      loadDashboard();
    } catch (err) {
      setCErr(err.response?.data?.detail || 'Failed to create group.');
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewInvite = async (codeOverride) => {
    const code = (codeOverride ?? joinCode).trim().toUpperCase();
    setJoinErr('');
    setInvitePreview(null);
    if (code.length < 4) {
      setJoinErr('Enter a valid group invitation code.');
      return;
    }
    setJoinBusy(true);
    try {
      const prev = await groupApi.previewInvite(code);
      setInvitePreview(prev);
    } catch (err) {
      setJoinErr(err.response?.data?.detail || 'Invitation not found.');
    } finally {
      setJoinBusy(false);
    }
  };

  const handleJoinGroup = async () => {
    setJoinErr('');
    setJoinBusy(true);
    try {
      const joined = await groupApi.join(joinCode.trim().toUpperCase());
      setShowJoin(false);
      setJoinCode('');
      setInvitePreview(null);
      setGroup(joined);
      setActiveGroupId(joined.id);
      notify(`Joined "${joined.name}"!`);
      loadDashboard();
    } catch (err) {
      setJoinErr(err.response?.data?.detail || 'Could not join group.');
    } finally {
      setJoinBusy(false);
    }
  };

  const handleAddItem = async (dish, qty = 1) => {
    if (!group) return;
    setBusy(true);
    try {
      const updated = await groupApi.addItem(group.id, {
        dish_id: dish.id || dish.dish_id,
        quantity: qty,
      });
      setGroup(updated);
      notify(`Added ${dish.name} to your contribution`);
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not add dish.', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateQty = async (itemId, nextQty) => {
    if (!group) return;
    try {
      const updated =
        nextQty <= 0
          ? await groupApi.deleteItem(group.id, itemId)
          : await groupApi.updateItem(group.id, itemId, { quantity: nextQty });
      setGroup(updated);
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not update item.', 'error');
    }
  };

  const handleSaveNote = async (itemId) => {
    if (!group) return;
    try {
      const updated = await groupApi.updateItem(group.id, itemId, {
        item_notes: itemNoteDrafts[itemId] ?? '',
      });
      setGroup(updated);
      notify('Note saved');
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not save note.', 'error');
    }
  };

  const handleSubmitContribution = async () => {
    if (!group || !myParticipant?.contribution_id) return;
    setBusy(true);
    try {
      const updated = await groupApi.updateContribution(group.id, myParticipant.contribution_id, {
        status: 'submitted',
      });
      setGroup(updated);
      notify('Your food selection has been submitted!');
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not submit contribution.', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleRotateInvite = async () => {
    if (!group) return;
    setBusy(true);
    try {
      const res = await groupApi.manageInvite(group.id, true);
      setLatestInviteCode(res.invite_code || '');
      setShareInfo({
        groupName: group.name,
        restaurantName: group.restaurant?.name || '',
        inviteCode: res.invite_code || '',
        inviteCodeHint: res.invite_code_hint || '',
      });
      notify('Generated a new invite code & QR!');
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not rotate invite.', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleLockToggle = async (locked) => {
    if (!group) return;
    setBusy(true);
    try {
      const updated = await groupApi.lock(group.id, locked);
      setGroup(updated);
      notify(locked ? 'Group ordering locked' : 'Group reopened for editing');
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not change lock state.', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleSplitChange = async (method) => {
    if (!group) return;
    try {
      const updated = await groupApi.update(group.id, { split_method: method });
      setGroup(updated);
      notify(`Cost split set to ${method === 'equal' ? 'Equal Split' : 'Individual Split'}`);
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not update split method.', 'error');
    }
  };

  const handleRemoveMember = async (uid, name) => {
    if (!group) return;
    try {
      const updated = await groupApi.removeMember(group.id, uid);
      setGroup(updated);
      notify(`Removed ${name} from group`);
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not remove member.', 'error');
    }
  };

  const handleLeave = async () => {
    if (!group) return;
    setBusy(true);
    try {
      await groupApi.leave(group.id);
      notify('You left the group');
      setActiveGroupId(null);
      setGroup(null);
      loadDashboard();
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not leave group.', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleCancelGroup = async () => {
    if (!group) return;
    setBusy(true);
    try {
      const updated = await groupApi.cancel(group.id, 'Cancelled by host');
      setGroup(updated);
      setConfirmCancel(false);
      notify('Group cancelled');
      loadDashboard();
    } catch (err) {
      notify(err.response?.data?.detail || 'Could not cancel group.', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleCheckout = async () => {
    if (!group) return;
    setBusy(true);
    try {
      const updated = await groupApi.checkout(group.id, {
        delivery_address: checkoutAddress.trim() || undefined,
      });
      setGroup(updated);
      setShowCheckoutModal(false);
      notify(`Combined group order ${updated.order_id} placed! Payment pending.`);
      loadDashboard();
      loadGroup(group.id, false);
    } catch (err) {
      notify(err.response?.data?.detail || 'Checkout failed.', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleAskAI = async (customPrompt) => {
    const q = (customPrompt ?? aiPrompt).trim();
    if (!q || !group || aiBusy) return;
    setAiBusy(true);
    setAiPrompt(q);
    try {
      const res = await groupApi.aiRecommend(group.id, q);
      setAiResult(res);
    } catch (err) {
      notify(err.response?.data?.detail || 'AI recommendation failed.', 'error');
    } finally {
      setAiBusy(false);
    }
  };

  // ==================== RENDER: GROUP DETAILS ====================
  if (activeGroupId) {
    const cart = group?.cart;
    const budgetInfo = cart?.budget_info;

    return (
      <div className="pb-16 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => {
              setActiveGroupId(null);
              setGroup(null);
              loadDashboard();
            }}
            className="inline-flex items-center gap-1.5 rounded-full border border-forest-900/15 bg-white px-4 py-2 text-xs font-semibold text-forest-900 hover:bg-cream-100"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> All Groups
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => loadGroup(activeGroupId, false)}
              className="inline-flex items-center gap-1.5 rounded-full border border-forest-900/15 bg-white px-3.5 py-2 text-xs font-semibold text-forest-900 hover:bg-cream-100"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${groupLoading ? 'animate-spin' : ''}`} /> Refresh
            </button>
            {group && (
              <button
                type="button"
                onClick={() =>
                  setShareInfo({
                    groupName: group.name,
                    restaurantName: group.restaurant?.name || '',
                    inviteCode: latestInviteCode || '',
                    inviteCodeHint: group.invite_code_hint || '',
                  })
                }
                className="btn-primary !py-2 !text-xs"
              >
                <QrCode className="h-3.5 w-3.5" /> Invite / QR
              </button>
            )}
          </div>
        </div>

        {groupLoading && !group ? (
          <div className="glass-panel rounded-3xl p-12 text-center text-sm text-forest-800/70">
            Loading group workspace…
          </div>
        ) : group ? (
          <>
            {/* Group Header Card */}
            <div className="rounded-3xl bg-forest-900 text-cream-50 p-6 shadow-card space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide ${
                        STATUS_STYLES[group.status] || 'bg-white/20 text-white'
                      }`}
                    >
                      {group.status.replace(/_/g, ' ')}
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium text-limeaccent-300">
                      <Clock className="h-3 w-3" /> {formatCountdown(group.order_deadline)}
                    </span>
                    <span className="rounded-full bg-white/10 px-2.5 py-0.5 text-[11px]">
                      {group.participant_count}/{group.max_participants} members
                    </span>
                  </div>
                  <h1 className="font-display text-2xl sm:text-3xl font-bold">{group.name}</h1>
                  <p className="text-xs sm:text-sm text-cream-100/80">
                    {group.restaurant?.name} • {group.restaurant?.cuisine} • {group.restaurant?.city} • Host:{' '}
                    <span className="font-semibold text-white">{group.host_name}</span>
                  </p>
                  {group.description && (
                    <p className="text-xs text-cream-100/70 max-w-2xl">{group.description}</p>
                  )}
                </div>

                <div className="rounded-2xl bg-white/10 px-4 py-3 text-right min-w-[160px]">
                  <div className="text-[10px] uppercase tracking-wide text-cream-100/70">Shared Total</div>
                  <div className="font-display text-2xl font-bold text-limeaccent-300">
                    ₹{(cart?.final_total || 0).toFixed(2)}
                  </div>
                  <div className="text-[11px] text-cream-100/75">
                    {cart?.total_items || 0} item(s) • {group.split_method === 'equal' ? 'Equal' : 'Individual'} split
                  </div>
                </div>
              </div>

              {/* Budget Bar */}
              {budgetInfo && (
                <div className="rounded-2xl bg-white/10 p-3.5 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="inline-flex items-center gap-1.5 font-semibold">
                      <Wallet className="h-3.5 w-3.5 text-limeaccent-300" />
                      Group Budget: ₹{budgetInfo.budget.toFixed(0)} {budgetInfo.hard_limit ? '(Hard Limit)' : '(Advisory)'}
                    </span>
                    <span className={budgetInfo.exceeded ? 'text-rose-300 font-bold' : 'text-limeaccent-300 font-semibold'}>
                      {budgetInfo.exceeded
                        ? `Exceeded by ₹${Math.abs(budgetInfo.remaining).toFixed(2)}`
                        : `₹${budgetInfo.remaining.toFixed(2)} remaining`}
                      {' '}({budgetInfo.utilization_pct}%)
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-white/15">
                    <div
                      className={`h-full rounded-full transition-all ${
                        budgetInfo.exceeded ? 'bg-rose-400' : 'bg-limeaccent-400'
                      }`}
                      style={{ width: `${Math.min(100, budgetInfo.utilization_pct)}%` }}
                    />
                  </div>
                </div>
              )}

              {/* Linked Order Banner */}
              {group.order && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-limeaccent-400/20 border border-limeaccent-400/40 px-4 py-3 text-xs">
                  <div className="flex items-center gap-2">
                    <PackageCheck className="h-4 w-4 text-limeaccent-300" />
                    <span>
                      Combined Order <strong className="font-mono">{group.order.id}</strong> — Status:{' '}
                      <strong>{group.order.status}</strong> • Total ₹{group.order.total_amount.toFixed(2)} •{' '}
                      <span className="underline">Payment pending</span>
                    </span>
                  </div>
                  {onOpenOrders && (
                    <button
                      type="button"
                      onClick={onOpenOrders}
                      className="rounded-full bg-limeaccent-400 px-3 py-1 font-bold text-forest-950"
                    >
                      Track Order
                    </button>
                  )}
                </div>
              )}
            </div>

            {/* Sub-navigation Tabs */}
            <div className="flex gap-2 overflow-x-auto pb-1">
              {[
                { id: 'menu', label: 'Menu & My Selection', icon: ShoppingBag },
                { id: 'cart', label: `Shared Cart & Split (${cart?.total_items || 0})`, icon: Wallet },
                { id: 'participants', label: `Participants (${group.participant_count})`, icon: UsersRound },
                { id: 'ai', label: 'Group AI Genie', icon: Bot },
                { id: 'host', label: group.is_host ? 'Host Controls & Log' : 'Activity & Updates', icon: Bell },
              ].map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setGroupTab(id)}
                  className={`shrink-0 inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-semibold transition ${
                    groupTab === id
                      ? 'bg-forest-800 text-limeaccent-300 shadow-sm'
                      : 'border border-forest-900/15 bg-white text-forest-900 hover:bg-cream-100'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" /> {label}
                </button>
              ))}
            </div>

            {/* ---------- TAB: MENU & MY CONTRIBUTION ---------- */}
            {groupTab === 'menu' && (
              <div className="grid gap-5 lg:grid-cols-12">
                <div className="lg:col-span-8 space-y-4">
                  <div className="glass-panel rounded-3xl p-4 flex flex-wrap gap-2 items-center">
                    <div className="relative flex-1 min-w-[200px]">
                      <Search className="h-4 w-4 text-forest-700/60 absolute left-3 top-2.5" />
                      <input
                        value={menuSearch}
                        onChange={(e) => setMenuSearch(e.target.value)}
                        onKeyDown={(e) => e.key === 'Enter' && loadGroupMenu(group.id, menuSearch, menuDiet)}
                        placeholder={`Search ${group.restaurant?.name} menu…`}
                        className="w-full rounded-full border border-forest-900/15 bg-white pl-9 pr-4 py-2 text-xs outline-none focus:border-forest-800"
                      />
                    </div>
                    <select
                      value={menuDiet}
                      onChange={(e) => {
                        setMenuDiet(e.target.value);
                        loadGroupMenu(group.id, menuSearch, e.target.value);
                      }}
                      className="rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
                    >
                      <option value="">All Diets</option>
                      <option value="veg">Veg</option>
                      <option value="jain">Jain</option>
                      <option value="egg">Egg</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => loadGroupMenu(group.id, menuSearch, menuDiet)}
                      className="btn-primary !py-2 !text-xs"
                    >
                      Filter
                    </button>
                  </div>

                  {menuLoading ? (
                    <div className="py-10 text-center text-xs text-forest-800/70">Loading menu…</div>
                  ) : (
                    <div className="grid gap-3 sm:grid-cols-2">
                      {(menuData.dishes || []).map((d) => {
                        const blocked = d.safety_status === 'conflict';
                        return (
                          <div
                            key={d.id}
                            className="rounded-3xl border border-forest-900/10 bg-white overflow-hidden shadow-sm flex flex-col"
                          >
                            <div className="relative h-32">
                              <DishImage
                                dishId={d.id}
                                dishName={d.name}
                                src={d.image_url}
                                className="h-full w-full object-cover"
                              />
                              <span
                                className={`absolute top-2 left-2 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                                  d.veg_type === 'veg'
                                    ? 'bg-emerald-600 text-white'
                                    : 'bg-rose-600 text-white'
                                }`}
                              >
                                {d.veg_type === 'veg' ? 'Veg' : d.veg_type === 'egg' ? 'Egg' : 'Non-Veg'}
                              </span>
                            </div>
                            <div className="p-3.5 flex-1 flex flex-col justify-between gap-2">
                              <div>
                                <div className="flex items-start justify-between gap-2">
                                  <h4 className="text-sm font-bold text-forest-950 leading-snug">{d.name}</h4>
                                  <span className="shrink-0 font-bold text-sm text-forest-900">₹{d.price}</span>
                                </div>
                                <div className="mt-1 flex flex-wrap gap-1.5 text-[10px] text-forest-800/70">
                                  <span>Spice {d.spice_level}/5</span>
                                  <span>• {d.prep_minutes} min</span>
                                  <span>• ★ {d.rating}</span>
                                </div>
                                {blocked && (
                                  <div className="mt-1.5 inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-bold text-rose-800">
                                    <ShieldAlert className="h-3 w-3" /> Allergen Conflict
                                  </div>
                                )}
                                {d.safety_status === 'unknown' && (
                                  <div className="mt-1.5 inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                                    <AlertTriangle className="h-3 w-3" /> Allergens Unverified
                                  </div>
                                )}
                              </div>

                              <button
                                type="button"
                                disabled={!canEditItems || blocked || busy}
                                onClick={() => handleAddItem(d, 1)}
                                className="btn-primary w-full !py-2 !text-xs disabled:opacity-50"
                              >
                                {blocked
                                  ? 'Blocked (Allergen)'
                                  : canEditItems
                                  ? 'Add to My Selection'
                                  : 'Ordering Locked'}
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* Sticky My Contribution Panel */}
                <div className="lg:col-span-4">
                  <div className="glass-panel rounded-3xl p-5 sticky top-24 space-y-4">
                    <div className="flex items-center justify-between">
                      <h3 className="font-display text-lg font-bold text-forest-950">My Contribution</h3>
                      <span className="rounded-full bg-cream-200 px-2.5 py-0.5 text-[10px] font-bold uppercase text-forest-900">
                        {myParticipant?.contribution_status || 'browsing'}
                      </span>
                    </div>

                    {(!myParticipant?.items || myParticipant.items.length === 0) ? (
                      <p className="text-xs text-forest-800/70 py-4 text-center">
                        No items added yet. Select dishes from the menu or ask Group AI Genie.
                      </p>
                    ) : (
                      <div className="space-y-3 max-h-[360px] overflow-y-auto pr-1">
                        {myParticipant.items.map((it) => (
                          <div
                            key={it.id}
                            className="rounded-2xl border border-forest-900/10 bg-white p-3 space-y-2"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <div className="text-xs font-bold text-forest-950 truncate">{it.dish_name}</div>
                                <div className="text-[11px] text-forest-800/70">
                                  ₹{it.unit_price} each • Line ₹{it.line_total.toFixed(2)}
                                </div>
                              </div>
                              {canEditItems && (
                                <button
                                  type="button"
                                  onClick={() => handleUpdateQty(it.id, 0)}
                                  className="text-rose-600 hover:bg-rose-50 rounded-lg p-1"
                                  title="Remove"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </button>
                              )}
                            </div>

                            {canEditItems && (
                              <>
                                <div className="flex items-center gap-2">
                                  <button
                                    type="button"
                                    onClick={() => handleUpdateQty(it.id, it.quantity - 1)}
                                    className="rounded-full border border-forest-900/15 p-1 hover:bg-cream-100"
                                  >
                                    <Minus className="h-3 w-3" />
                                  </button>
                                  <span className="text-xs font-bold min-w-[20px] text-center">{it.quantity}</span>
                                  <button
                                    type="button"
                                    onClick={() => handleUpdateQty(it.id, it.quantity + 1)}
                                    className="rounded-full border border-forest-900/15 p-1 hover:bg-cream-100"
                                  >
                                    <Plus className="h-3 w-3" />
                                  </button>
                                </div>
                                <div className="flex gap-1.5">
                                  <input
                                    value={itemNoteDrafts[it.id] ?? (it.item_notes || '')}
                                    onChange={(e) =>
                                      setItemNoteDrafts((p) => ({ ...p, [it.id]: e.target.value }))
                                    }
                                    placeholder="Optional note (e.g. less oil)…"
                                    className="flex-1 rounded-xl border border-forest-900/10 bg-cream-50 px-2.5 py-1 text-[11px] outline-none"
                                  />
                                  <button
                                    type="button"
                                    onClick={() => handleSaveNote(it.id)}
                                    className="rounded-xl bg-cream-200 px-2.5 py-1 text-[10px] font-bold text-forest-900 hover:bg-cream-300"
                                  >
                                    Save
                                  </button>
                                </div>
                              </>
                            )}
                          </div>
                        ))}
                      </div>
                    )}

                    <div className="border-t border-forest-900/10 pt-3 space-y-2 text-xs">
                      <div className="flex justify-between">
                        <span className="text-forest-800/75">My Food Subtotal</span>
                        <span className="font-bold">₹{(myParticipant?.subtotal || 0).toFixed(2)}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-forest-800/75">My Estimated Payable ({group.split_method})</span>
                        <span className="font-bold text-forest-950">
                          ₹{(myParticipant?.split?.payable_amount || 0).toFixed(2)}
                        </span>
                      </div>
                      <button
                        type="button"
                        disabled={!canEditItems || !myParticipant?.items?.length || busy}
                        onClick={handleSubmitContribution}
                        className="btn-primary w-full !py-2.5 !text-xs disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {myParticipant?.contribution_status === 'submitted'
                          ? 'Update Submitted Selection'
                          : 'Submit My Contribution'}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* ---------- TAB: SHARED CART & COST SPLIT ---------- */}
            {groupTab === 'cart' && (
              <div className="grid gap-5 lg:grid-cols-12">
                <div className="lg:col-span-7 space-y-3">
                  {(cart?.participants || []).map((p) => (
                    <div key={p.user_id} className="glass-panel rounded-3xl p-4 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-forest-800 text-[11px] font-bold text-limeaccent-300">
                            {p.display_name.slice(0, 2).toUpperCase()}
                          </span>
                          <div>
                            <div className="text-sm font-bold text-forest-950">
                              {p.display_name} {p.is_me && '(You)'}
                            </div>
                            <div className="text-[11px] text-forest-800/70 capitalize">
                              {p.role} • {p.contribution_status.replace(/_/g, ' ')}
                            </div>
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="text-xs text-forest-800/70">Food ₹{p.subtotal.toFixed(2)}</div>
                          <div className="text-sm font-bold text-forest-950">
                            Pay ₹{(p.split?.payable_amount || 0).toFixed(2)}
                          </div>
                        </div>
                      </div>

                      {p.items.length === 0 ? (
                        <p className="text-xs text-forest-800/60 pl-10">No dishes selected yet.</p>
                      ) : (
                        <ul className="pl-10 space-y-1 text-xs">
                          {p.items.map((it) => (
                            <li key={it.id} className="flex justify-between gap-2 text-forest-900">
                              <span>
                                {it.dish_name} × {it.quantity}
                                {it.item_notes ? <em className="text-forest-700/70"> — {it.item_notes}</em> : null}
                              </span>
                              <span className="font-semibold shrink-0">₹{it.line_total.toFixed(2)}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}
                </div>

                <div className="lg:col-span-5">
                  <div className="glass-panel rounded-3xl p-5 space-y-4">
                    <div className="flex items-center justify-between">
                      <h3 className="font-display text-lg font-bold text-forest-950">Cost Summary &amp; Split</h3>
                      <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-bold text-amber-900">
                        Payment Pending
                      </span>
                    </div>

                    {group.is_host && !group.order_id && group.status !== 'CANCELLED' && (
                      <div className="grid grid-cols-2 gap-2">
                        {['individual', 'equal'].map((m) => (
                          <button
                            key={m}
                            type="button"
                            onClick={() => handleSplitChange(m)}
                            className={`rounded-2xl border py-2 text-xs font-semibold transition ${
                              group.split_method === m
                                ? 'border-forest-800 bg-forest-800 text-limeaccent-300'
                                : 'border-forest-900/15 bg-white text-forest-900 hover:bg-cream-100'
                            }`}
                          >
                            {m === 'individual' ? 'Individual Split' : 'Equal Split'}
                          </button>
                        ))}
                      </div>
                    )}

                    <div className="space-y-1.5 text-xs border-t border-forest-900/10 pt-3">
                      <div className="flex justify-between"><span>Group Food Subtotal</span><span className="font-semibold">₹{(cart?.subtotal || 0).toFixed(2)}</span></div>
                      <div className="flex justify-between"><span>GST / Taxes</span><span>₹{(cart?.tax_amount || 0).toFixed(2)}</span></div>
                      <div className="flex justify-between"><span>Delivery Fee ({group.fulfillment_type})</span><span>{cart?.delivery_fee === 0 ? 'FREE' : `₹${(cart?.delivery_fee || 0).toFixed(2)}`}</span></div>
                      <div className="flex justify-between"><span>Discount</span><span>₹{(cart?.discount_amount || 0).toFixed(2)}</span></div>
                      <div className="flex justify-between text-base font-bold text-forest-950 border-t border-forest-900/10 pt-2">
                        <span>Final Combined Total</span>
                        <span>₹{(cart?.final_total || 0).toFixed(2)}</span>
                      </div>
                    </div>

                    <p className="text-[11px] text-forest-800/70">
                      Exact paise rounding ensures all individual allocations add up to ₹{(cart?.final_total || 0).toFixed(2)}.
                      No payment has been collected yet — settlement is marked <strong>Pending</strong>.
                    </p>

                    {group.is_host && !group.order_id && group.status !== 'CANCELLED' && (
                      <button
                        type="button"
                        disabled={!cart?.total_items || busy}
                        onClick={() => setShowCheckoutModal(true)}
                        className="btn-primary w-full !py-2.5 !text-xs disabled:opacity-50"
                      >
                        Proceed to Combined Checkout
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* ---------- TAB: PARTICIPANTS ---------- */}
            {groupTab === 'participants' && (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {(cart?.participants || []).map((p) => (
                  <div key={p.user_id} className="glass-panel rounded-3xl p-4 flex flex-col gap-3">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-3">
                        {p.avatar_url ? (
                          <img src={p.avatar_url} alt={p.display_name} className="h-10 w-10 rounded-full object-cover" />
                        ) : (
                          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-forest-800 text-xs font-bold text-limeaccent-300">
                            {p.display_name.slice(0, 2).toUpperCase()}
                          </span>
                        )}
                        <div>
                          <div className="text-sm font-bold text-forest-950">{p.display_name}</div>
                          <div className="text-[11px] text-forest-800/70 capitalize">{p.role}</div>
                        </div>
                      </div>
                      <span className="rounded-full bg-cream-200 px-2.5 py-0.5 text-[10px] font-bold uppercase text-forest-900">
                        {p.contribution_status.replace(/_/g, ' ')}
                      </span>
                    </div>
                    <div className="flex justify-between text-xs text-forest-800/80 border-t border-forest-900/10 pt-2">
                      <span>Subtotal: <strong>₹{p.subtotal.toFixed(2)}</strong></span>
                      <span>Joined {new Date(p.joined_at).toLocaleDateString()}</span>
                    </div>
                    {group.is_host && p.role !== 'host' && !group.order_id && (
                      <button
                        type="button"
                        onClick={() => handleRemoveMember(p.user_id, p.display_name)}
                        className="rounded-full border border-rose-200 bg-rose-50 px-3 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                      >
                        Remove Member
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* ---------- TAB: GROUP AI GENIE ---------- */}
            {groupTab === 'ai' && (
              <div className="glass-panel rounded-3xl p-5 space-y-4">
                <div>
                  <h3 className="font-display text-xl font-bold text-forest-950 inline-flex items-center gap-2">
                    <Sparkles className="h-5 w-5 text-forest-700" /> Group AI Food Assistant
                  </h3>
                  <p className="text-xs text-forest-800/75 mt-0.5">
                    Searches only <strong>{group.restaurant?.name}</strong>&apos;s verified menu while respecting anonymized participant diets &amp; allergens.
                  </p>
                </div>

                <div className="flex flex-wrap gap-2">
                  {AI_QUICK_PROMPTS.map((q) => (
                    <button
                      key={q}
                      type="button"
                      onClick={() => handleAskAI(q)}
                      disabled={aiBusy}
                      className="rounded-full border border-forest-900/15 bg-white px-3 py-1.5 text-[11px] font-semibold text-forest-900 hover:border-forest-800 hover:bg-limeaccent-400/15 transition"
                    >
                      {q}
                    </button>
                  ))}
                </div>

                <div className="flex gap-2">
                  <input
                    value={aiPrompt}
                    onChange={(e) => setAiPrompt(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && handleAskAI()}
                    placeholder="Ask for group food combos, low-spice dishes, or allergy-safe picks…"
                    className="flex-1 rounded-full border border-forest-900/15 bg-white px-4 py-2.5 text-xs outline-none focus:border-forest-800"
                  />
                  <button
                    type="button"
                    disabled={aiBusy || !aiPrompt.trim()}
                    onClick={() => handleAskAI()}
                    className="btn-primary !py-2.5 !text-xs disabled:opacity-50"
                  >
                    <Send className="h-3.5 w-3.5" /> {aiBusy ? 'Thinking…' : 'Ask Genie'}
                  </button>
                </div>

                {aiResult && (
                  <div className="space-y-4 pt-2 border-t border-forest-900/10">
                    <div className="rounded-2xl bg-forest-900/5 border border-forest-900/10 p-4 text-sm text-forest-950 whitespace-pre-wrap">
                      {aiResult.reply}
                      {aiResult.unknown_allergen_warning && (
                        <div className="mt-2 inline-flex items-center gap-1.5 rounded-xl bg-amber-100 px-3 py-1.5 text-xs font-semibold text-amber-900">
                          <AlertTriangle className="h-3.5 w-3.5" /> Some items have incomplete allergen data — confirm safety before ordering.
                        </div>
                      )}
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                      {(aiResult.recommendations || []).map((d) => (
                        <div key={d.dish_id} className="rounded-2xl border border-forest-900/10 bg-white overflow-hidden flex flex-col">
                          <DishImage dishId={d.dish_id} dishName={d.name} src={d.image_url} className="h-28 w-full object-cover" />
                          <div className="p-3 flex-1 flex flex-col justify-between gap-2">
                            <div>
                              <div className="text-xs font-bold text-forest-950">{d.name}</div>
                              <div className="text-[11px] text-forest-800/70">₹{d.price} • {d.veg_type} • Spice {d.spice_level}/5</div>
                            </div>
                            <button
                              type="button"
                              disabled={!canEditItems || busy}
                              onClick={() => handleAddItem(d, 1)}
                              className="btn-primary w-full !py-1.5 !text-[11px] disabled:opacity-50"
                            >
                              Add to My Selection
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* ---------- TAB: HOST CONTROLS & ACTIVITY ---------- */}
            {groupTab === 'host' && (
              <div className="grid gap-5 lg:grid-cols-12">
                <div className="lg:col-span-5 space-y-4">
                  <div className="glass-panel rounded-3xl p-5 space-y-3">
                    <h3 className="font-display text-lg font-bold text-forest-950">
                      {group.is_host ? 'Host Control Panel' : 'Member Actions'}
                    </h3>

                    {group.is_host ? (
                      <div className="space-y-2.5">
                        {!group.order_id && group.status !== 'CANCELLED' && (
                          <>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleLockToggle(group.status !== 'LOCKED')}
                              className="btn-secondary w-full !py-2.5 !text-xs"
                            >
                              {group.status === 'LOCKED' ? <Unlock className="h-3.5 w-3.5" /> : <Lock className="h-3.5 w-3.5" />}
                              {group.status === 'LOCKED' ? 'Reopen Ordering' : 'Lock Group Ordering'}
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={handleRotateInvite}
                              className="btn-secondary w-full !py-2.5 !text-xs"
                            >
                              <QrCode className="h-3.5 w-3.5" /> Rotate Invite Code &amp; QR
                            </button>
                            <button
                              type="button"
                              disabled={!cart?.total_items || busy}
                              onClick={() => setShowCheckoutModal(true)}
                              className="btn-primary w-full !py-2.5 !text-xs disabled:opacity-50"
                            >
                              Checkout Combined Order
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmCancel(true)}
                              className="w-full rounded-full border border-rose-200 bg-rose-50 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                            >
                              Cancel Group
                            </button>
                          </>
                        )}
                      </div>
                    ) : (
                      !group.order_id && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={handleLeave}
                          className="w-full inline-flex items-center justify-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 py-2.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                        >
                          <LogOut className="h-3.5 w-3.5" /> Leave Group
                        </button>
                      )
                    )}
                  </div>

                  {notifications.length > 0 && (
                    <div className="glass-panel rounded-3xl p-5 space-y-2.5">
                      <h4 className="font-display text-base font-bold text-forest-950">Your Notifications</h4>
                      <ul className="space-y-2 text-xs max-h-60 overflow-y-auto">
                        {notifications.map((n) => (
                          <li key={n.id} className="rounded-xl bg-white p-2.5 border border-forest-900/10">
                            <div className="text-forest-950">{n.message}</div>
                            <div className="text-[10px] text-forest-800/60 mt-0.5">
                              {new Date(n.created_at).toLocaleString()}
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>

                <div className="lg:col-span-7">
                  <div className="glass-panel rounded-3xl p-5 space-y-3">
                    <h3 className="font-display text-lg font-bold text-forest-950">Group Activity Timeline</h3>
                    {activity.length === 0 ? (
                      <p className="text-xs text-forest-800/70">No activity recorded yet.</p>
                    ) : (
                      <ul className="space-y-2.5 text-xs">
                        {activity.map((a) => (
                          <li key={a.id} className="flex items-start gap-2.5 rounded-2xl bg-white p-3 border border-forest-900/10">
                            <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-forest-700" />
                            <div className="min-w-0">
                              <div className="text-forest-950">{a.summary}</div>
                              <div className="text-[10px] text-forest-800/60 mt-0.5">
                                {new Date(a.created_at).toLocaleString()}
                              </div>
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </div>
            )}
          </>
        ) : null}

        {/* Checkout Confirmation Modal */}
        {showCheckoutModal && group && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-950/60 backdrop-blur-sm p-4" onClick={() => setShowCheckoutModal(false)}>
            <div className="w-full max-w-lg rounded-3xl bg-white p-6 shadow-2xl space-y-4" onClick={(e) => e.stopPropagation()}>
              <div className="flex items-center justify-between">
                <h3 className="font-display text-xl font-bold text-forest-950">Confirm Combined Checkout</h3>
                <button type="button" onClick={() => setShowCheckoutModal(false)}><X className="h-4 w-4" /></button>
              </div>
              <div className="text-xs text-forest-800/80 space-y-1">
                <div>Restaurant: <strong>{group.restaurant?.name}</strong></div>
                <div>Participants: <strong>{group.participant_count}</strong> • Items: <strong>{cart?.total_items}</strong></div>
                <div>Split Method: <strong className="capitalize">{group.split_method}</strong></div>
                <div className="text-sm font-bold text-forest-950 pt-1">
                  Final Total: ₹{(cart?.final_total || 0).toFixed(2)} (Payment Pending)
                </div>
              </div>
              {group.fulfillment_type === 'delivery' && (
                <div>
                  <label className="block text-xs font-semibold text-forest-900 mb-1">Delivery Address</label>
                  <input
                    value={checkoutAddress}
                    onChange={(e) => setCheckoutAddress(e.target.value)}
                    className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 text-xs outline-none"
                  />
                </div>
              )}
              <div className="flex gap-2 justify-end">
                <button type="button" onClick={() => setShowCheckoutModal(false)} className="btn-secondary !text-xs">Back</button>
                <button type="button" disabled={busy} onClick={handleCheckout} className="btn-primary !text-xs">
                  {busy ? 'Placing Order…' : 'Place One Combined Order'}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Cancel Group Confirmation Modal */}
        {confirmCancel && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-950/60 backdrop-blur-sm p-4" onClick={() => setConfirmCancel(false)}>
            <div className="w-full max-w-sm rounded-3xl bg-white p-6 shadow-2xl space-y-4" onClick={(e) => e.stopPropagation()}>
              <h3 className="font-display text-lg font-bold text-forest-950">Cancel this group?</h3>
              <p className="text-xs text-forest-800/75">Invitations will be revoked and members will be notified.</p>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setConfirmCancel(false)} className="btn-secondary !text-xs">Keep Group</button>
                <button type="button" disabled={busy} onClick={handleCancelGroup} className="rounded-full bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700">
                  Confirm Cancel
                </button>
              </div>
            </div>
          </div>
        )}

        {shareInfo && (
          <GroupQrShareModal
            {...shareInfo}
            isHost={Boolean(group?.is_host)}
            rotating={busy}
            onRotate={handleRotateInvite}
            onClose={() => setShareInfo(null)}
          />
        )}
      </div>
    );
  }

  // ==================== RENDER: LANDING DASHBOARD ====================
  const stats = dashboard?.stats || {
    active_groups: 0,
    groups_joined: 0,
    pending_contributions: 0,
    completed_group_orders: 0,
  };

  return (
    <div className="pb-16 space-y-6">
      <div className="rounded-3xl bg-forest-900 text-cream-50 p-6 sm:p-8 shadow-card flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1.5 max-w-2xl">
          <div className="inline-flex items-center gap-1.5 rounded-full bg-limeaccent-400/20 px-3 py-1 text-[11px] font-bold text-limeaccent-300">
            <UsersRound className="h-3.5 w-3.5" /> Collaborative Ordering
          </div>
          <h1 className="font-display text-3xl sm:text-4xl font-bold">Group Food Share</h1>
          <p className="text-sm text-cream-100/80">
            Good food tastes better together. Create a group, invite friends and enjoy one shared food order.
          </p>
        </div>

        <div className="flex flex-wrap gap-2.5">
          <button type="button" onClick={() => setShowJoin(true)} className="inline-flex items-center gap-1.5 rounded-full border border-white/25 bg-white/10 px-5 py-2.5 text-xs font-semibold text-white hover:bg-white/20 transition">
            <UserPlus className="h-4 w-4" /> Join a Group
          </button>
          <button type="button" onClick={() => setShowCreate(true)} className="inline-flex items-center gap-1.5 rounded-full bg-limeaccent-400 px-5 py-2.5 text-xs font-bold text-forest-950 hover:bg-limeaccent-300 transition shadow-sm">
            <Plus className="h-4 w-4" /> Create a Group
          </button>
        </div>
      </div>

      {/* 4 Real Dashboard Summary Cards */}
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        {[
          { label: 'Active Groups', value: stats.active_groups, icon: UsersRound },
          { label: 'Groups Joined', value: stats.groups_joined, icon: CheckCircle2 },
          { label: 'Pending Contributions', value: stats.pending_contributions, icon: Clock },
          { label: 'Completed Group Orders', value: stats.completed_group_orders, icon: PackageCheck },
        ].map(({ label, value, icon: Icon }) => (
          <div key={label} className="glass-panel rounded-3xl p-4 flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-forest-800 text-limeaccent-300">
              <Icon className="h-4 w-4" />
            </div>
            <div>
              <div className="font-display text-2xl font-bold text-forest-950">{value}</div>
              <div className="text-[11px] font-medium text-forest-800/70">{label}</div>
            </div>
          </div>
        ))}
      </div>

      {error && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          <span>{error}</span>
          <button type="button" onClick={loadDashboard} className="inline-flex items-center gap-1 rounded-full border border-rose-300 bg-white px-3 py-1 font-semibold">
            <RotateCcw className="h-3 w-3" /> Retry
          </button>
        </div>
      )}

      {loading ? (
        <div className="glass-panel rounded-3xl p-12 text-center text-sm text-forest-800/70">
          Loading your food groups…
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="lg:col-span-8 space-y-5">
            {/* My Active Groups */}
            <section className="space-y-3">
              <h2 className="font-display text-xl font-bold text-forest-950">My Active Groups</h2>
              {(!dashboard?.groups || dashboard.groups.length === 0) ? (
                <div className="glass-panel rounded-3xl p-10 text-center space-y-3">
                  <UsersRound className="h-10 w-10 mx-auto text-forest-700/50" />
                  <h3 className="font-display text-lg font-bold text-forest-950">No food groups yet</h3>
                  <p className="text-xs text-forest-800/70 max-w-md mx-auto">
                    Start a group for your team lunch, hostel dinner, or weekend hangout — or join one using an invite code.
                  </p>
                  <div className="flex justify-center gap-2 pt-1">
                    <button type="button" onClick={() => setShowCreate(true)} className="btn-primary !text-xs">Create a Group</button>
                    <button type="button" onClick={() => setShowJoin(true)} className="btn-secondary !text-xs">Join a Group</button>
                  </div>
                </div>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2">
                  {dashboard.groups.map((g) => (
                    <button
                      key={g.id}
                      type="button"
                      onClick={() => setActiveGroupId(g.id)}
                      className="glass-panel rounded-3xl p-4 text-left hover:border-forest-800/40 transition space-y-2.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${STATUS_STYLES[g.status] || 'bg-cream-200 text-forest-900'}`}>
                          {g.status.replace(/_/g, ' ')}
                        </span>
                        <span className="text-[11px] font-semibold text-forest-800/70 capitalize">{g.my_role}</span>
                      </div>
                      <div>
                        <div className="font-display text-lg font-bold text-forest-950 truncate">{g.name}</div>
                        <div className="text-xs text-forest-800/75 truncate">
                          {g.restaurant?.name} • {g.restaurant?.city}
                        </div>
                      </div>
                      <div className="flex items-center justify-between text-[11px] text-forest-800/75 border-t border-forest-900/10 pt-2">
                        <span>{g.participant_count}/{g.max_participants} members</span>
                        <span className="font-bold text-forest-950">₹{g.food_subtotal.toFixed(0)}</span>
                        <span>{formatCountdown(g.order_deadline)}</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </section>

            {/* Recent Group Orders */}
            {dashboard?.recent_orders?.length > 0 && (
              <section className="space-y-3">
                <h2 className="font-display text-xl font-bold text-forest-950">Recent Group Orders</h2>
                <div className="space-y-2">
                  {dashboard.recent_orders.map((o) => (
                    <button
                      key={o.id}
                      type="button"
                      onClick={() => setActiveGroupId(o.id)}
                      className="w-full glass-panel rounded-2xl p-3.5 flex flex-wrap items-center justify-between gap-2 text-left text-xs hover:border-forest-800/40"
                    >
                      <div>
                        <span className="font-bold text-forest-950">{o.name}</span>
                        <span className="text-forest-800/70"> • Order <span className="font-mono">{o.order_id}</span></span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-forest-950">₹{o.food_subtotal.toFixed(2)}</span>
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${STATUS_STYLES[o.status] || 'bg-cream-200'}`}>
                          {o.status}
                        </span>
                      </div>
                    </button>
                  ))}
                </div>
              </section>
            )}
          </div>

          <div className="lg:col-span-4 space-y-4">
            <div className="glass-panel rounded-3xl p-4 space-y-2.5">
              <h3 className="font-display text-base font-bold text-forest-950 inline-flex items-center gap-1.5">
                <Bell className="h-4 w-4 text-forest-700" /> Notifications
              </h3>
              {(!dashboard?.notifications || dashboard.notifications.length === 0) ? (
                <p className="text-xs text-forest-800/65">No group notifications yet.</p>
              ) : (
                <ul className="space-y-2 text-xs max-h-56 overflow-y-auto">
                  {dashboard.notifications.map((n) => (
                    <li key={n.id} className="rounded-xl bg-white p-2.5 border border-forest-900/10">
                      <div className="font-semibold text-forest-950">{n.message}</div>
                      <div className="text-[10px] text-forest-800/60 mt-0.5">{n.group_name}</div>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="glass-panel rounded-3xl p-4 space-y-2.5">
              <h3 className="font-display text-base font-bold text-forest-950">Group Activity History</h3>
              {(!dashboard?.activity || dashboard.activity.length === 0) ? (
                <p className="text-xs text-forest-800/65">Group updates will appear here.</p>
              ) : (
                <ul className="space-y-2 text-xs max-h-64 overflow-y-auto">
                  {dashboard.activity.map((a) => (
                    <li key={a.id} className="rounded-xl bg-white p-2.5 border border-forest-900/10">
                      <div className="text-forest-950">{a.summary}</div>
                      <div className="text-[10px] text-forest-800/60 mt-0.5">
                        {a.group_name} • {new Date(a.created_at).toLocaleString()}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ---------- CREATE GROUP MODAL ---------- */}
      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-950/60 backdrop-blur-sm p-4" onClick={() => setShowCreate(false)}>
          <form
            onSubmit={handleCreateGroup}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-3xl bg-white p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-display text-2xl font-bold text-forest-950">Create a Food Group</h3>
              <button type="button" onClick={() => setShowCreate(false)}><X className="h-5 w-5" /></button>
            </div>

            {cErr && <div className="rounded-2xl bg-rose-50 border border-rose-200 px-3.5 py-2.5 text-xs text-rose-800">{cErr}</div>}

            <div className="grid gap-3 sm:grid-cols-2 text-xs">
              <div className="sm:col-span-2">
                <label className="block font-semibold text-forest-900 mb-1">Group Name *</label>
                <input
                  required
                  value={cName}
                  onChange={(e) => setCName(e.target.value)}
                  placeholder="e.g. Friday Team Lunch"
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 outline-none focus:border-forest-800"
                />
              </div>

              <div className="sm:col-span-2">
                <label className="block font-semibold text-forest-900 mb-1">Restaurant (Open Only) *</label>
                <input
                  value={restSearch}
                  onChange={(e) => setRestSearch(e.target.value)}
                  placeholder="Search open restaurants by name, cuisine, or city…"
                  className="w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-1.5 mb-2 outline-none focus:border-forest-800"
                />
                <select
                  required
                  value={cRestId}
                  onChange={(e) => setCRestId(e.target.value)}
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 outline-none"
                >
                  {restLoading && <option>Loading restaurants…</option>}
                  {filteredRestaurants.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name} — {r.cuisine} ({r.city}) ★{r.rating}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-forest-900 mb-1">Order Deadline *</label>
                <input
                  type="datetime-local"
                  required
                  value={cDeadline}
                  onChange={(e) => setCDeadline(e.target.value)}
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 outline-none"
                />
              </div>

              <div>
                <label className="block font-semibold text-forest-900 mb-1">Max Participants</label>
                <input
                  type="number"
                  min={2}
                  max={50}
                  value={cMax}
                  onChange={(e) => setCMax(e.target.value)}
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 outline-none"
                />
              </div>

              <div>
                <label className="block font-semibold text-forest-900 mb-1">Fulfillment</label>
                <select value={cFulfill} onChange={(e) => setCFulfill(e.target.value)} className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 outline-none">
                  <option value="delivery">Delivery</option>
                  <option value="pickup">Pickup (No Delivery Fee)</option>
                </select>
              </div>

              <div>
                <label className="block font-semibold text-forest-900 mb-1">Cost Split Method</label>
                <select value={cSplit} onChange={(e) => setCSplit(e.target.value)} className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 outline-none">
                  <option value="individual">Individual Split</option>
                  <option value="equal">Equal Split</option>
                </select>
              </div>

              <div>
                <label className="block font-semibold text-forest-900 mb-1">Group Budget (₹, optional)</label>
                <input
                  type="number"
                  min={1}
                  value={cBudget}
                  onChange={(e) => setCBudget(e.target.value)}
                  placeholder="e.g. 1500"
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 outline-none"
                />
              </div>

              <div>
                <label className="block font-semibold text-forest-900 mb-1">Min Order (₹, optional)</label>
                <input
                  type="number"
                  min={1}
                  value={cMinOrder}
                  onChange={(e) => setCMinOrder(e.target.value)}
                  placeholder="e.g. 300"
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 outline-none"
                />
              </div>

              <label className="sm:col-span-2 inline-flex items-center gap-2 text-xs text-forest-900 cursor-pointer">
                <input type="checkbox" checked={cHardBudget} onChange={(e) => setCHardBudget(e.target.checked)} className="rounded accent-forest-800" />
                Enforce budget as a hard spending limit (blocks items exceeding budget)
              </label>

              <div className="sm:col-span-2">
                <label className="block font-semibold text-forest-900 mb-1">Description (optional)</label>
                <textarea
                  rows={2}
                  value={cDesc}
                  onChange={(e) => setCDesc(e.target.value)}
                  placeholder="Notes for your group…"
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2 outline-none"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowCreate(false)} className="btn-secondary !text-xs">Cancel</button>
              <button type="submit" disabled={busy} className="btn-primary !text-xs">
                {busy ? 'Creating…' : 'Create Group & Get Invite QR'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* ---------- JOIN GROUP MODAL ---------- */}
      {showJoin && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-950/60 backdrop-blur-sm p-4" onClick={() => setShowJoin(false)}>
          <div className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <h3 className="font-display text-2xl font-bold text-forest-950">Join a Group</h3>
              <button type="button" onClick={() => setShowJoin(false)}><X className="h-5 w-5" /></button>
            </div>

            <div className="flex gap-2">
              <input
                value={joinCode}
                onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
                placeholder="Enter invite code (e.g. TG-A1B2-C3D4)"
                className="flex-1 rounded-2xl border border-forest-900/15 bg-cream-50 px-3.5 py-2.5 font-mono text-xs uppercase outline-none focus:border-forest-800"
              />
              <button type="button" disabled={joinBusy} onClick={() => handlePreviewInvite()} className="btn-secondary !py-2 !text-xs">
                Preview
              </button>
            </div>

            {joinErr && <div className="rounded-2xl bg-rose-50 border border-rose-200 px-3.5 py-2.5 text-xs text-rose-800">{joinErr}</div>}

            {invitePreview && (
              <div className="rounded-2xl border border-limeaccent-400/60 bg-limeaccent-400/10 p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-display text-base font-bold text-forest-950">{invitePreview.name}</span>
                  <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${STATUS_STYLES[invitePreview.status] || 'bg-white'}`}>
                    {invitePreview.status}
                  </span>
                </div>
                <div className="text-forest-800/80">
                  {invitePreview.restaurant?.name} • {invitePreview.restaurant?.cuisine} • Host: <strong>{invitePreview.host_name}</strong>
                </div>
                <div className="text-forest-800/80">
                  Members: {invitePreview.participant_count}/{invitePreview.max_participants} • {formatCountdown(invitePreview.order_deadline)}
                </div>
                {!invitePreview.is_joinable && invitePreview.reason && (
                  <div className="text-rose-700 font-semibold">{invitePreview.reason}</div>
                )}
              </div>
            )}

            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setShowJoin(false)} className="btn-secondary !text-xs">Close</button>
              <button
                type="button"
                disabled={joinBusy || !invitePreview?.is_joinable}
                onClick={handleJoinGroup}
                className="btn-primary !text-xs disabled:opacity-50"
              >
                {joinBusy ? 'Joining…' : 'Join Group'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
