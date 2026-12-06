import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import App from "./App";
import { PcmPlayer } from "./audio/pcmPlayer";
import { ActiveQuoteCard } from "./components/ActiveQuoteCard";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { HeaderBar } from "./components/HeaderBar";
import { KarigarStageBoard } from "./components/KarigarStageBoard";
import { OwnerApprovalModal } from "./components/OwnerApprovalModal";
import { SlabInventoryTable } from "./components/SlabInventoryTable";
import { StageAuditDrawer } from "./components/StageAuditDrawer";
import { HINGLISH_SAMPLE_PROMPTS, TranscriptStream } from "./components/TranscriptStream";
import { toSafeUserErrorMessage } from "./services/apiClient";
import { LiveWsClient } from "./services/wsClient";
import { consoleReducer, initialConsoleState } from "./state/consoleStore";
import type { ActiveQuoteState, ApprovalGateState, MarbleSlab, MoortiOrder } from "./types/contracts";

describe("Phase 6 & 7 Operational Console & Audio Pipeline", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("flushes scheduled 24kHz PCM buffer sources immediately on barge-in flush()", () => {
    const stopSpy = vi.fn();
    const disconnectSpy = vi.fn();
    const fakeSource = {
      buffer: null,
      connect: vi.fn(),
      start: vi.fn(),
      stop: stopSpy,
      disconnect: disconnectSpy,
      onended: null as (() => void) | null,
    };

    const fakeContext = {
      state: "running",
      currentTime: 1.25,
      destination: {},
      resume: vi.fn(),
      close: vi.fn(),
      createBuffer: vi.fn(() => ({
        duration: 0.25,
        copyToChannel: vi.fn(),
      })),
      createBufferSource: vi.fn(() => fakeSource),
    };

    vi.stubGlobal(
      "AudioContext",
      vi.fn(function () {
        return fakeContext;
      })
    );
    const stateSpy = vi.fn();
    const player = new PcmPlayer({ onPlaybackStateChange: stateSpy });

    const pcm = new ArrayBuffer(960); // 480 samples
    player.enqueuePcm(pcm);
    expect(fakeSource.start).toHaveBeenCalledTimes(1);
    expect(stateSpy).toHaveBeenCalledWith(true, expect.any(Number));

    player.flush();
    expect(stopSpy).toHaveBeenCalledWith(0);
    expect(disconnectSpy).toHaveBeenCalledTimes(1);
    expect(stateSpy).toHaveBeenLastCalledWith(false, 0);
  });

  it("retries WebSocket connection with 3-attempt exponential backoff before failing", () => {
    vi.useFakeTimers();
    const instances: Array<{
      onopen: (() => void) | null;
      onclose: ((evt: { code: number }) => void) | null;
      onmessage: ((evt: { data: string | ArrayBuffer }) => void) | null;
      readyState: number;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    }> = [];

    const FakeWebSocket = Object.assign(
      vi.fn(function () {
        const sock = {
          onopen: null,
          onclose: null,
          onmessage: null,
          readyState: 1,
          binaryType: "arraybuffer",
          send: vi.fn(),
          close: vi.fn(),
        };
        instances.push(sock);
        return sock;
      }),
      { OPEN: 1 }
    );
    vi.stubGlobal("WebSocket", FakeWebSocket);

    const onReconnecting = vi.fn();
    const onDisconnected = vi.fn();
    const client = new LiveWsClient({
      onOpen: vi.fn(),
      onServerEvent: vi.fn(),
      onAudioData: vi.fn(),
      onReconnecting,
      onDisconnected,
    });

    client.connect();
    expect(instances).toHaveLength(1);

    // Attempt 1 (1000ms)
    instances[0].onclose?.({ code: 1006 });
    expect(onReconnecting).toHaveBeenCalledWith(1);
    vi.advanceTimersByTime(1000);
    expect(instances).toHaveLength(2);

    // Attempt 2 (2000ms)
    instances[1].onclose?.({ code: 1006 });
    expect(onReconnecting).toHaveBeenCalledWith(2);
    vi.advanceTimersByTime(2000);
    expect(instances).toHaveLength(3);

    // Attempt 3 (4000ms)
    instances[2].onclose?.({ code: 1006 });
    expect(onReconnecting).toHaveBeenCalledWith(3);
    vi.advanceTimersByTime(4000);
    expect(instances).toHaveLength(4);

    // Exhausted retries
    instances[3].onclose?.({ code: 1006 });
    expect(onDisconnected).toHaveBeenCalledWith(true);
  });

  it("sends periodic PING heartbeats while connected and renews session on 1006/4401 drop", async () => {
    vi.useFakeTimers();
    const instances: Array<{
      onopen: (() => void) | null;
      onclose: ((evt: { code: number }) => void) | null;
      onmessage: ((evt: { data: string | ArrayBuffer }) => void) | null;
      readyState: number;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    }> = [];

    const FakeWebSocket = Object.assign(
      vi.fn(function () {
        const sock = {
          onopen: null,
          onclose: null,
          onmessage: null,
          readyState: 1,
          binaryType: "arraybuffer",
          send: vi.fn(),
          close: vi.fn(),
        };
        instances.push(sock);
        return sock;
      }),
      { OPEN: 1 }
    );
    vi.stubGlobal("WebSocket", FakeWebSocket);

    const onOpen = vi.fn();
    const onReconnecting = vi.fn();
    const onDisconnected = vi.fn();
    const onEnsureSession = vi.fn().mockResolvedValue(true);

    const client = new LiveWsClient({
      onOpen,
      onServerEvent: vi.fn(),
      onAudioData: vi.fn(),
      onReconnecting,
      onDisconnected,
      onEnsureSession,
    });

    client.connect();
    expect(instances).toHaveLength(1);

    // Handshake rejection (e.g. stale token across Cloud Run restart -> browser reports 1006)
    instances[0].onclose?.({ code: 1006 });
    expect(onReconnecting).toHaveBeenCalledWith(1);
    await vi.advanceTimersByTimeAsync(1000);
    expect(onEnsureSession).toHaveBeenCalledTimes(1);
    expect(instances).toHaveLength(2);

    // Once reconnected socket opens, periodic PING keepalive runs every 20s
    instances[1].onopen?.();
    expect(onOpen).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(20000);
    expect(instances[1].send).toHaveBeenCalledTimes(1);
    expect(JSON.parse(instances[1].send.mock.calls[0][0] as string).type).toBe("PING");

    // Stale first socket closing must not disrupt active socket
    instances[0].onclose?.({ code: 1006 });
    expect(onDisconnected).not.toHaveBeenCalled();

    client.disconnect();
    expect(instances[1].close).toHaveBeenCalledTimes(1);
  });

  it("syncs QUOTE_UPDATED, STAGE_UPDATED, and AUDIO_INTERRUPTED in consoleReducer", () => {
    let state = consoleReducer(initialConsoleState, {
      type: "WS_EVENT",
      envelope: {
        type: "QUOTE_UPDATED",
        ts: "2026-12-02T12:00:00Z",
        payload: {
          draft_id: "DRF-1",
          slab_id: "SLB-MAK-002",
          deity_name: "Radha-Krishna",
          size_inches: 30,
          marble_type: "Makrana Albeta",
          base_amount: 160000,
          discount_pct: 10,
          quoted_amount: 144000,
          approval_status: "PENDING_OWNER",
        },
      },
    });
    expect(state.activeQuote?.quoted_amount).toBe(144000);
    expect(state.highlightedSlabId).toBe("SLB-MAK-002");

    state = consoleReducer(state, {
      type: "WS_EVENT",
      envelope: {
        type: "AUDIO_INTERRUPTED",
        ts: "2026-12-02T12:00:01Z",
        payload: { reason: "BARGE_IN", turn_id: "T1" },
      },
    });
    expect(state.audioActivity).toBe("INTERRUPTED");
    expect(state.aiRms).toBe(0);

    state = consoleReducer(state, {
      type: "WS_EVENT",
      envelope: {
        type: "STAGE_UPDATED",
        ts: "2026-12-02T12:00:02Z",
        payload: {
          order_id: "ORD-2026-999",
          deity_name: "Radha-Krishna",
          size_inches: 30,
          marble_type: "Makrana Albeta",
          to_stage: "BLOCK_CUTTING",
          assigned_karigar: "Mahesh Kumawat",
          updated_at: "2026-12-02T12:00:02Z",
        },
      },
    });
    expect(state.orders[0].order_id).toBe("ORD-2026-999");
    expect(state.highlightedOrderId).toBe("ORD-2026-999");
  });

  it("renders 3 clickable Hinglish prompts and escapes transcript strings as plain text", () => {
    const onSelect = vi.fn();
    const { rerender } = render(<TranscriptStream items={[]} onSelectSamplePrompt={onSelect} />);

    for (const prompt of HINGLISH_SAMPLE_PROMPTS) {
      expect(screen.getByText(new RegExp(prompt))).toBeInTheDocument();
    }
    fireEvent.click(screen.getByText(new RegExp(HINGLISH_SAMPLE_PROMPTS[0])));
    expect(onSelect).toHaveBeenCalledWith(HINGLISH_SAMPLE_PROMPTS[0]);

    rerender(
      <TranscriptStream
        items={[
          {
            kind: "speech",
            id: "1",
            turn_id: "T1",
            speaker: "USER",
            text: '<script>alert("xss")</script>',
            interrupted: false,
            isFinal: true,
            ts: "2026-12-02T12:00:00Z",
          },
        ]}
        onSelectSamplePrompt={onSelect}
      />
    );
    expect(screen.getByText('<script>alert("xss")</script>')).toBeInTheDocument();
  });

  it("validates E.164 phone edits without clearing inputs and retries failed WhatsApp", async () => {
    const onCustomerUpdated = vi.fn();
    const onReceiptUpdated = vi.fn();
    const quote: ActiveQuoteState = {
      draft_id: "DRF-1",
      order_id: "ORD-2026-500",
      slab_id: "SLB-MAK-002",
      deity_name: "Ganesha",
      size_inches: 24,
      marble_type: "Makrana Albeta",
      base_amount: 80000,
      discount_pct: 5,
      quoted_amount: 76000,
      approval_status: "AUTO_APPROVED",
      customer_name: "Kiran Patel",
      customer_phone: "+919829000000",
      receipt_status: "DELIVERY_FAILED",
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          order_id: "ORD-2026-500",
          receipt_status: "MOCK_SENT",
          updated_at: "2026-12-02T12:10:00Z",
          preview_text: "Receipt sent",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <ActiveQuoteCard
        quote={quote}
        maxAutoDiscountPct={5}
        role="SALESPERSON"
        pulseTick={0}
        onCustomerUpdated={onCustomerUpdated}
        onReceiptUpdated={onReceiptUpdated}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const phoneInput = screen.getByLabelText("WhatsApp (+91...)");
    fireEvent.change(phoneInput, { target: { value: "9829000001" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Contact" }));

    expect(screen.getByText(/E.164 format/i)).toBeInTheDocument();
    expect(phoneInput).toHaveValue("9829000001");

    fireEvent.click(screen.getByRole("button", { name: "Retry WhatsApp" }));
    await waitFor(() => {
      expect(onReceiptUpdated).toHaveBeenCalledWith(
        expect.objectContaining({ order_id: "ORD-2026-500", receipt_status: "MOCK_SENT" })
      );
    });
  });

  it("enforces Shop Owner role, PIN validation, and blocks Escape on OwnerApprovalModal", async () => {
    const onResolved = vi.fn();
    const gate: ApprovalGateState = {
      draft_id: "DRF-10",
      deity_name: "Radha-Krishna",
      size_inches: 30,
      marble_type: "Makrana Albeta",
      requested_discount_pct: 10,
      max_auto_discount_pct: 5,
      margin_impact_inr: 8000,
      quoted_amount: 144000,
      timeout_seconds: 30,
      quote_hash: "abc123",
      opened_at_ms: Date.now(),
    };

    const { rerender } = render(
      <OwnerApprovalModal gate={gate} role="SALESPERSON" onResolved={onResolved} />
    );
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve Discount" })).toBeDisabled();

    // Escape must not close or approve the gate.
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(onResolved).not.toHaveBeenCalled();

    rerender(<OwnerApprovalModal gate={gate} role="SHOP_OWNER" onResolved={onResolved} />);
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          target_id: "DRF-10",
          approval_status: "OWNER_APPROVED",
          resolved_at: "2026-12-02T12:00:00Z",
          order_committed: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    fireEvent.change(screen.getByLabelText("4-Digit Owner PIN Fallback"), {
      target: { value: "4829" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Approve Discount" }));

    await waitFor(() => {
      expect(onResolved).toHaveBeenCalledWith({
        target_id: "DRF-10",
        approval_status: "OWNER_APPROVED",
      });
    });
  });

  it("keeps empty Karigar stage columns intact, filters slabs, and closes Audit Drawer on Escape", () => {
    const orders: MoortiOrder[] = [
      {
        order_id: "ORD-1",
        slab_id: "SLB-1",
        customer_name: "A",
        customer_phone: "+919829011111",
        deity_name: "Ganesha",
        size_inches: 24,
        marble_type: "Makrana Albeta",
        quoted_amount: 78000,
        discount_pct: 5,
        approval_status: "AUTO_APPROVED",
        current_stage: "FINE_DETAILING",
        assigned_karigar: "Ramu Karigar",
        receipt_status: "SENT",
        updated_at: "2026-12-02T12:00:00Z",
      },
    ];
    const onSelectOrder = vi.fn();
    render(
      <KarigarStageBoard
        orders={orders}
        loading={false}
        searchQuery=""
        highlightedOrderId={null}
        onSelectOrder={onSelectOrder}
      />
    );
    expect(screen.getAllByText("No idols in this stage").length).toBeGreaterThanOrEqual(4);

    const slabs: MarbleSlab[] = [
      {
        slab_id: "SLB-1",
        marble_type: "Makrana Albeta",
        height_inches: 30,
        width_inches: 20,
        depth_inches: 16,
        rate_per_sqft: 2650,
        status: "AVAILABLE",
      },
    ];
    render(
      <SlabInventoryTable
        slabs={slabs}
        loading={false}
        searchQuery="Nonexistent"
        highlightedSlabId={null}
      />
    );
    expect(screen.getByText("No exact slab match in inventory")).toBeInTheDocument();

    const onClose = vi.fn();
    render(
      <StageAuditDrawer
        order={orders[0]}
        logs={[
          {
            log_id: "L1",
            order_id: "ORD-1",
            karigar_name: "Ramu Karigar",
            from_stage: "ROUGH_CARVING",
            to_stage: "FINE_DETAILING",
            voice_transcript: "Move Ganesha to fine detailing",
            timestamp: "2026-12-02T12:00:00Z",
          },
        ]}
        loading={false}
        onClose={onClose}
      />
    );
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("scrubs internal stack/DB traces in apiClient and isolates render crashes in ErrorBoundary", () => {
    expect(
      toSafeUserErrorMessage(
        'Traceback (most recent call last): File "/app/backend/main.py" sqlite3.OperationalError',
        "Service temporarily unavailable."
      )
    ).toBe("Service temporarily unavailable.");

    const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    function Bomb(): never {
      throw new Error("Internal database sqlite error at /Users/dev/secret.db");
    }

    render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>
    );

    expect(screen.getByText("Console encountered an unexpected error")).toBeInTheDocument();
    expect(screen.queryByText(/sqlite/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/\/Users\//)).not.toBeInTheDocument();
    errSpy.mockRestore();
  });

  it("renders custom 404 page on unknown path, clickable logo navigates home, and mobile menu toggles cleanly", () => {
    window.history.pushState({}, "", "/unknown-route");
    vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise(() => {}));

    render(<App />);
    expect(screen.getByText("Error 404")).toBeInTheDocument();
    expect(screen.getByText("Console page not found")).toBeInTheDocument();
    expect(document.title).toBe("Page Not Found (404) — ShilpVani");

    fireEvent.click(screen.getByRole("link", { name: "Back to ShilpVani Console" }));
    expect(window.location.pathname).toBe("/");
    expect(document.title).toContain("ShilpVani");
    cleanup();

    const onLogoClick = vi.fn();
    render(
      <HeaderBar
        health={{
          status: "ok",
          db: "connected",
          whatsapp_mode: "SANDBOX",
          max_auto_discount_pct: 5,
          app_env: "development",
        }}
        session={{
          session_id: "SES-1",
          role: "SALESPERSON",
          mode: "SHOWROOM",
          expires_at: "2026-12-06T00:00:00Z",
          owner_verified: false,
        }}
        isInitializing={false}
        error={null}
        voiceStatus="IDLE"
        audioActivity="IDLE"
        micRms={0}
        aiRms={0}
        onLogoClick={onLogoClick}
        onStartVoice={vi.fn()}
        onStopVoice={vi.fn()}
        onModeChange={vi.fn()}
        onRoleChange={vi.fn()}
        onLogout={vi.fn()}
        onStartSession={vi.fn()}
      />
    );

    const menuToggle = screen.getByRole("button", { name: "Open console menu" });
    fireEvent.click(menuToggle);
    expect(screen.getByRole("region", { name: "Mobile Console Controls" })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(
      screen.queryByRole("region", { name: "Mobile Console Controls" })
    ).not.toBeInTheDocument();
  });

  it("makes customer phone numbers clickable and displays success and drawer error messages", async () => {
    const onCustomerUpdated = vi.fn();
    const onReceiptUpdated = vi.fn();
    const quote: ActiveQuoteState = {
      draft_id: "DRF-2",
      order_id: "ORD-2026-701",
      slab_id: "SLB-MAK-002",
      deity_name: "Ganesha",
      size_inches: 24,
      marble_type: "Makrana Albeta",
      base_amount: 80000,
      discount_pct: 5,
      quoted_amount: 76000,
      approval_status: "AUTO_APPROVED",
      customer_name: "Meera Desai",
      customer_phone: "+919829011111",
      receipt_status: "NOT_SENT",
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          order_id: "ORD-2026-701",
          customer_name: "Meera R. Desai",
          customer_phone: "+919829011112",
          updated_at: "2026-12-05T12:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <ActiveQuoteCard
        quote={quote}
        maxAutoDiscountPct={5}
        role="SALESPERSON"
        pulseTick={0}
        onCustomerUpdated={onCustomerUpdated}
        onReceiptUpdated={onReceiptUpdated}
      />
    );

    const telLink = screen.getByRole("link", { name: "Call Meera Desai at +919829011111" });
    expect(telLink).toHaveAttribute("href", "tel:+919829011111");

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Customer Name"), {
      target: { value: "Meera R. Desai" },
    });
    fireEvent.change(screen.getByLabelText("WhatsApp (+91...)"), {
      target: { value: "+919829011112" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Contact" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Please confirm customer consent for WhatsApp updates before saving."
    );

    fireEvent.click(screen.getByLabelText(/Customer explicitly consents/i));
    fireEvent.click(screen.getByRole("button", { name: "Save Contact" }));

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent("Customer contact saved.");
    });

    render(
      <StageAuditDrawer
        order={{
          order_id: "ORD-2026-701",
          slab_id: "SLB-MAK-002",
          customer_name: "Meera Desai",
          customer_phone: "+919829011111",
          deity_name: "Ganesha",
          size_inches: 24,
          marble_type: "Makrana Albeta",
          quoted_amount: 76000,
          discount_pct: 5,
          approval_status: "AUTO_APPROVED",
          current_stage: "FINE_DETAILING",
          assigned_karigar: "Ramu Karigar",
          receipt_status: "NOT_SENT",
          updated_at: "2026-12-05T12:00:00Z",
        }}
        logs={[]}
        loading={false}
        error="Unable to load carving stage history."
        onClose={vi.fn()}
      />
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Unable to load carving stage history.");
  });

  it("displays custom pricing and credit/udhaar owner gate badges in Quote Card and Approval Modal", () => {
    const customQuote: ActiveQuoteState = {
      draft_id: "DRF-99",
      order_id: null,
      slab_id: "SLB-MAK-003",
      deity_name: "Radha-Krishna",
      size_inches: 30,
      marble_type: "Makrana Dungri",
      base_amount: 85000,
      discount_pct: 0,
      quoted_amount: 72000,
      is_custom_pricing: true,
      payment_terms: "CREDIT_UDHAAR",
      credit_days: 30,
      approval_reasons: ["CUSTOM_PRICING", "CREDIT_UDHAAR"],
      approval_status: "PENDING_OWNER",
      customer_name: "Kishan Singh",
      customer_phone: "+919829055551",
      receipt_status: "NOT_SENT",
    };

    render(
      <ActiveQuoteCard
        quote={customQuote}
        maxAutoDiscountPct={5}
        role="SALESPERSON"
        pulseTick={0}
        onCustomerUpdated={vi.fn()}
        onReceiptUpdated={vi.fn()}
      />
    );
    expect(screen.getByText("Custom Price (Owner Gate)")).toBeInTheDocument();
    expect(screen.getByText("Udhaar • Net 30d (Owner Gate)")).toBeInTheDocument();

    const gate: ApprovalGateState = {
      draft_id: "DRF-99",
      deity_name: "Radha-Krishna",
      size_inches: 30,
      marble_type: "Makrana Dungri",
      requested_discount_pct: 0,
      max_auto_discount_pct: 5,
      margin_impact_inr: 8750,
      quoted_amount: 72000,
      is_custom_pricing: true,
      payment_terms: "CREDIT_UDHAAR",
      credit_days: 30,
      approval_reasons: ["CUSTOM_PRICING", "CREDIT_UDHAAR"],
      timeout_seconds: 30,
      quote_hash: "customhash99",
      opened_at_ms: Date.now(),
    };
    render(<OwnerApprovalModal gate={gate} role="SHOP_OWNER" onResolved={vi.fn()} />);
    expect(
      screen.getByText("Owner Approval Required — Custom Pricing / Credit")
    ).toBeInTheDocument();
    expect(screen.getByText("Custom Rate Override")).toBeInTheDocument();
    expect(screen.getByText("Credit / Udhaar (30 Days)")).toBeInTheDocument();
  });
});
