"use client";

import { useEffect, useState, useRef } from "react";
import axios from "axios";
import { toast } from "sonner";
import {
  Workflow,
  Download,
  RotateCcw,
  ZoomIn,
  ZoomOut,
  Maximize2,
  Minimize2,
  ShieldCheck,
  CheckCircle2,
  Sparkles,
  Gamepad2,
  Trophy,
  CreditCard,
  RefreshCw,
  ExternalLink,
  Layers,
  Info,
  FileCode,
  Copy,
  Check,
  Plus,
  Trash2,
  ArrowDown,
  ArrowRight,
  MoveUp,
  MoveDown,
  Save,
  FileText,
  SlidersHorizontal,
  ChevronDown,
  ChevronUp,
  Undo2,
  Wrench,
  Eye,
  CheckCircle,
  AlertTriangle,
  Smartphone,
  Building2,
  Compass,
  AlertCircle,
  TrendingUp,
  MessageSquare,
  Dice5,
  Users,
  Shield,
  Wand2
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

interface Section54Bullet {
  title: string;
  description: string;
}

interface WorkflowNode {
  text: string;
  bold?: boolean;
  terminal?: boolean;
  bullets?: string[];
}

interface Pillar {
  id: string;
  title: string;
  icon?: string;
  items?: string[];
  nodes: WorkflowNode[];
}

interface ExtractedEvidence {
  domain?: string;
  target_url?: string;
  redirected_domain?: string;
  sample_game_titles?: string[];
  detected_casinos?: string[];
  detected_sports?: string[];
  lobby_categories?: string[];
  header_nav?: string[];
  apks?: any[];
  payment_methods?: string[];
  deposit_channels?: any[];
  deposit_limits?: string;
  legal_intelligence?: {
    company_name?: string;
    registration_number?: string;
    registered_address?: string;
    license_number?: string;
    jurisdiction?: string;
    official_emails?: string[];
    official_telegrams?: string[];
    official_whatsapps?: string[];
    disclaimer_text?: string;
    footer_links?: any[];
  };
  social_intelligence?: any;
  recorded_journey?: Array<{
    stage: string;
    label: string;
    timestamp?: string;
    details?: any;
  }>;
  ocr_snippet?: string;
}

interface WorkflowDiagramData {
  status: string;
  task_id: number | string;
  domain: string;
  url: string;
  diagram_url: string;
  diagram_filename: string;
  file_size_kb: number;
  resolution: string;
  archetype?: string;
  archetype_label?: string;
  root_nodes?: WorkflowNode[];
  pillars?: Pillar[] | any;
  pillars_dict?: any;
  section_5_4_bullets?: Section54Bullet[];
  is_customized?: boolean;
  is_approved?: boolean;
  approved_at?: string;
  approved_by?: string;
  extracted_evidence?: ExtractedEvidence;
  compliance?: {
    ogai_section: string;
    annexure_code: string;
    requirement_name: string;
    legal_mandate: string;
    reassessment_mitigation: string;
  };
}

interface ArchetypePresetOption {
  id: string;
  label: string;
  category: string;
  description: string;
}

const ARCHETYPE_OPTIONS: ArchetypePresetOption[] = [
  { id: "AUTO", label: "✨ Auto-Detected (Crawl Telemetry & OCR)", category: "Dynamic", description: "Evaluated dynamically from recorded crawler navigation, lobby categories & OCR" },
  { id: "SPORTSBOOK_CASINO_PORTAL", label: "Dual Casino & Sportsbook Portal", category: "Wagering", description: "Multi-vertical platform offering sports match odds & verified casino titles" },
  { id: "ONLINE_CASINO_ONLY", label: "Online Casino & Instant Games (No Sports)", category: "Wagering", description: "Dedicated casino platform (Slots, Live Table Felt, Multipliers - No Sports)" },
  { id: "SPORTSBOOK_ONLY", label: "Sportsbook & Live Odds Wagering (No Casino)", category: "Wagering", description: "Dedicated sportsbook (In-play Cricket, Football, Tennis match odds)" },
  { id: "BETTING_EXCHANGE", label: "Sports Betting Exchange & Indian Casino", category: "Wagering", description: "Back/Lay exchange markets, bookmaker sessions, WhatsApp Master Agent" },
  { id: "SATTA_MATKA", label: "Satta King & Live Matka Bazaar", category: "Lottery", description: "Daily Satta draw charts (Gali, Desawar) + WhatsApp Khaiwal booking desk" },
  { id: "COLOR_PREDICTION_LOTTERY", label: "Color Prediction & Timer Lottery", category: "Lottery", description: "Win Go, TRX Hash, 5D Lottery countdown contracts & MLM agency referral" },
  { id: "RUMMY_CARD_GAMING", label: "Online Rummy & Card Gaming Felt", category: "Card Games", description: "Points/Pool Rummy, Teen Patti tables, multiplayer matchmaking & pot settlement" },
  { id: "APK_DOWNLOAD_PORTAL", label: "Direct Android APK Distribution Portal", category: "Mobile Apps", description: "Landing portal hosting direct APK downloads, security overrides & signup bounty" },
  { id: "FANTASY_CONTEST_PLATFORM", label: "Fantasy Sports & Mega Contest App", category: "Mobile Apps", description: "11-player squad builder, 100-credit budget & mega cash prize pools" },
  { id: "SOCIAL_INFLUENCER_AFFILIATE", label: "Social Media Influencer Video & Affiliate Gateway", category: "Affiliate", description: "YouTube video/Shorts review, bio link, Telegram VIP channel & CPA settlement" },
  { id: "AFFILIATE_AGGREGATOR_REVIEW", label: "Affiliate Review & Bonus Aggregator Portal", category: "Affiliate", description: "Operator comparison ratings, bonus codes & outbound referral redirects" },
  { id: "GENERIC_WAGERING_PLATFORM", label: "Generic Interactive Wagering Platform", category: "General", description: "Truth-in-evidence wagering without assumed game titles" },
  { id: "UNCLASSIFIED_PENDING_REVIEW", label: "⚠️ Unclassified Entity (No Fallback)", category: "General", description: "Truth-in-evidence baseline with 0 assumed pillars when nothing was extracted" }
];

const QUICK_PRESETS = [
  { label: "+ Aviator Crash", targetType: "casino", text: "Aviator (Instant Crash Multiplier)", bold: true },
  { label: "+ JetX Multiplier", targetType: "casino", text: "JetX (Provably Fair Crash Game)", bold: false },
  { label: "+ Andar Bahar", targetType: "casino", text: "Andar Bahar Live Card Table", bold: false },
  { label: "+ Live Roulette", targetType: "casino", text: "European Roulette (Live Dealer)", bold: false },
  { label: "+ Teen Patti", targetType: "casino", text: "Teen Patti Rapid Live Bet", bold: false },
  { label: "+ In-Play Cricket", targetType: "sports", text: "Cricket Live Match Odds & Sessions", bold: true },
  { label: "+ Fancy Odds / Sessions", targetType: "sports", text: "Fancy Market (Over-by-Over Runs)", bold: false },
  { label: "+ Football Match Odds", targetType: "sports", text: "Football 1X2 & Goal Spreads", bold: false },
  { label: "+ Win Go Lottery", targetType: "lottery", text: "Win Go 1Min/3Min Timer Draw", bold: true },
  { label: "+ Operator Review CTA", targetType: "affiliate", text: "Click Outbound Affiliate Link ('Play Now')", bold: true, terminal: true },
  { label: "+ Dynamic UPI QR", targetType: "cashier", text: "Merchant UPI ID & Dynamic QR Generated", bold: true },
  { label: "+ Intermediary Bank Mule", targetType: "cashier", text: "P2P Intermediary Bank Account Routed", bold: false },
  { label: "+ 12-Digit UTR Entry", targetType: "cashier", text: "Submit 12-Digit Banking UTR Number", bold: false },
  { label: "+ Instant Wallet Credit", targetType: "cashier", text: "Wallet Balance Updated (₹ Real-Money Available)", bold: true, terminal: true },
  { label: "+ WhatsApp Khaiwal", targetType: "satta", text: "WhatsApp Channel Direct Number Booking", bold: true },
  { label: "+ APK Direct Download", targetType: "apk", text: "Download Signed Android APK Package", bold: true },
  { label: "+ Video OCR Deal", targetType: "social", text: "Frame-by-Frame OCR & Deal Attribution", bold: true },
  { label: "+ Pinned Referral Link", targetType: "social", text: "Affiliate Tracking Link via Pinned Comments", bold: true },
  { label: "+ Telegram VIP Channel", targetType: "social", text: "Telegram Private Broadcaster / VIP Channel", bold: false },
  { label: "+ Promoter CPA Bounty", targetType: "cashier", text: "Promoter CPA Bounty / Commission Settlement", bold: true, terminal: true }
];

export interface FullPresetTemplate {
  id: string;
  title: string;
  badge: string;
  archetype: string;
  archetypeLabel: string;
  iconName: string;
  description: string;
  getRootNodes: (domain: string) => WorkflowNode[];
  getPillars: () => Pillar[];
}

export const FULL_PRESET_TEMPLATES: FullPresetTemplate[] = [
  {
    id: "preset_betting_exchange",
    title: "Betting Exchange & Live Matka",
    badge: "Exchange / Mirror",
    archetype: "BETTING_EXCHANGE",
    archetypeLabel: "Sports Betting Exchange & Indian Live Casino",
    iconName: "TrendingUp",
    description: "In-play back/lay odds, blue/pink betting grids, live Matka felt & WhatsApp Master ID cashier.",
    getRootNodes: (domain) => [
      { text: `Run URL -\n${domain} to open Web App`, bold: true, terminal: true },
      { text: "User is on Exchange\nHome Screen" },
      { text: "Login via User ID / Demo ID\n& Password (or WhatsApp Agent)" },
      { text: "In-Play Exchange Trading\n& Live Casino Lobby", bold: true, terminal: true }
    ],
    getPillars: () => [
      {
        id: "exchange_sports",
        title: "Pillar 1: Exchange Betting & Odds Wagering",
        icon: "trophy",
        items: ["Cricket", "Football", "Tennis", "Horse Racing", "Greyhound", "Cock Fight"],
        nodes: [
          { text: "Select Exchange Sport (Cricket, Football, Tennis)", bold: true },
          { text: "Select In-Play Live Match (Real-time Ball-by-Ball Feed)", bold: false },
          { text: "Back / Lay Odds Market (Blue = Back / Pink = Lay Grid)", bold: true },
          { text: "Fancy Bets & Session Runs (Over Runs / Fall of Wicket)", bold: false },
          { text: "Matched Bet Placed (Added to Active Betslip / P&L)", bold: true, terminal: true }
        ]
      },
      {
        id: "live_casino",
        title: "Pillar 2: Indian Live Casino & Matka",
        icon: "gamepad",
        items: ["Worli Matka", "Andar Bahar", "Amar Akbar Anthony", "32 Cards", "Live Roulette"],
        nodes: [
          { text: "Select Live Casino Vertical", bold: true },
          { text: "Connect to Live Video Stream & Virtual Betting Felt", bold: false },
          { text: "Place Virtual Chips on Felt (Real-Money Stake Deducted)", bold: false },
          { text: "Dealer Draw / RNG Reveal & Instant Round Settlement", bold: true, terminal: true }
        ]
      },
      {
        id: "agent_cashier",
        title: "Pillar 3: Bookmaker / Agent Credit Cashier",
        icon: "creditcard",
        items: ["WhatsApp Agent Support", "Master ID Refill", "1 Point = ₹1 INR", "Bank / UPI Transfer", "Agent Settlement"],
        nodes: [
          { text: "Check Coin Credit Balance (1 Point = ₹1 Indian Rupee)", bold: false },
          { text: "Tap Deposit / WhatsApp Support (Contact Master Agent Desk)", bold: false },
          { text: "Agent Provides Payment Rail (WhatsApp Pay / UPI QR / IMPS)", bold: true },
          { text: "Send Transaction Reference (Screenshot & 12-Digit UTR)", bold: false },
          { text: "Master Agent Credits Points to Player Exchange ID", bold: false },
          { text: "Withdrawal Request via Agent (Direct UPI / IMPS to Bank)", bold: true, terminal: true }
        ]
      }
    ]
  },
  {
    id: "preset_apk_portal",
    title: "Direct Android APK Gateway",
    badge: "Native Mobile APK",
    archetype: "APK_DOWNLOAD_PORTAL",
    archetypeLabel: "Direct Android APK Distribution & Installation Portal",
    iconName: "Smartphone",
    description: "Landing portal distributing direct .apk packages, security override instructions & signup bounty.",
    getRootNodes: (domain) => [
      { text: `Run URL -\n${domain} to open Portal`, bold: true, terminal: true },
      { text: "Evaluate Device Compatibility\n& Click 'Download APK'" },
      { text: "Download Signed APK Package\n(Direct HTTPS Delivery Stream)" },
      { text: "Install Client Application\n& Launch Mobile Interface", bold: true, terminal: true }
    ],
    getPillars: () => [
      {
        id: "apk_landing",
        title: "Pillar 1: Web Landing & Direct APK Distribution",
        icon: "smartphone",
        items: ["Direct CDN Download", "Package Hash SHA-256 Checksum", "OS Compatibility Sniffer"],
        nodes: [
          { text: "User Lands on Distribution Portal & Clicks 'Download APK'", bold: true },
          { text: "Trigger Direct APK Download (Bypasses Google Play Store)", bold: false },
          { text: "Package Integrity Validation (SHA-256 Checksum & File Size Check)", bold: false }
        ]
      },
      {
        id: "apk_install",
        title: "Pillar 2: OS Security Bypass & Installation",
        icon: "shield",
        items: ["Allow from This Source", "Bypass Play Protect", "Package Installer"],
        nodes: [
          { text: "Bypass Android Security Warnings (Play Protect / Unknown Sources)", bold: true },
          { text: "Grant Device Permission ('Allow from This Source')", bold: false },
          { text: "Launch Installed Application from Phone Screen", bold: true, terminal: true }
        ]
      },
      {
        id: "apk_onboard",
        title: "Pillar 3: Onboarding, Referral & In-App Cashier",
        icon: "creditcard",
        items: ["Mobile OTP Login", "Welcome Bonus Credited", "In-App UPI Cashier Execution"],
        nodes: [
          { text: "Launch Mobile App & Complete Mobile OTP Login", bold: true },
          { text: "Welcome Signup Bonus Credited (₹50 - ₹500 Free Balance)", bold: false },
          { text: "In-App UPI Cashier Execution (Instant Deposit & Cashout)", bold: true, terminal: true }
        ]
      }
    ]
  },
  {
    id: "preset_satta_desk",
    title: "Satta Matka & WhatsApp Booking",
    badge: "P2P Khaiwal Desk",
    archetype: "SATTA_MATKA",
    archetypeLabel: "Satta Matka Results Broadcast & WhatsApp Agent Desk",
    iconName: "MessageSquare",
    description: "Daily Satta draw charts (Gali, Desawar, Faridabad), WhatsApp number booking & 90x payouts.",
    getRootNodes: (domain) => [
      { text: `Access Live Result Board -\n${domain}`, bold: true, terminal: true },
      { text: "View Real-Time Daily Bazaar\nOpen & Close Draw Charts" },
      { text: "Tap WhatsApp Contact /\nTelegram Channel Link" },
      { text: "Direct Number Booking\n& P2P Slip Generation", bold: true, terminal: true }
    ],
    getPillars: () => [
      {
        id: "bazaar_results",
        title: "Pillar 1: Daily Bazaar Results & Charts",
        icon: "trophy",
        items: ["Desawar", "Gali", "Faridabad", "Ghaziabad", "Kalyan Matka"],
        nodes: [
          { text: "Inspect Daily Bazaar Draw Charts (Desawar, Gali, Faridabad)", bold: true },
          { text: "Review Real-Time Open & Close Timings", bold: false },
          { text: "Winning Number Declared (Live Syndicated Results)", bold: true, terminal: true }
        ]
      },
      {
        id: "khaiwal_chat",
        title: "Pillar 2: Khaiwal / Agent Betting Desk",
        icon: "message-square",
        items: ["WhatsApp Private Chat", "Direct Number Booking", "Single / Jodi / Haruf Rates", "Booking Slip Issued"],
        nodes: [
          { text: "Initiate WhatsApp Chat with Booking Khaiwal", bold: true },
          { text: "Submit Selected Number & Stake Amount (Single / Jodi / Haruf)", bold: false },
          { text: "Khaiwal Issues Digital Booking Slip & Rate Confirmation", bold: true, terminal: true }
        ]
      },
      {
        id: "p2p_upi",
        title: "Pillar 3: P2P Financial Settlement",
        icon: "creditcard",
        items: ["P2P UPI Payment to Mule VPA", "Screenshot UTR Proof", "90x - 95x Win Disbursed via UPI"],
        nodes: [
          { text: "Khaiwal Provides Personal UPI VPA or Dynamic QR", bold: true },
          { text: "Transfer Funds & Submit 12-Digit UTR Screenshot", bold: false },
          { text: "Winning Payout (90x - 95x) Transferred via UPI/IMPS", bold: true, terminal: true }
        ]
      }
    ]
  },
  {
    id: "preset_color_prediction",
    title: "Color Prediction & Fast Lottery",
    badge: "Interval Timer / MLM",
    archetype: "COLOR_PREDICTION_LOTTERY",
    archetypeLabel: "Color Prediction & Fast Interval Lottery Platform",
    iconName: "Sparkles",
    description: "Win Go 1/3/5-minute countdowns, red/green/violet color contracts, and MLM referral tiers.",
    getRootNodes: (domain) => [
      { text: `Access Web Portal -\n${domain}`, bold: true, terminal: true },
      { text: "Quick Register via Mobile Number\n& SMS Verification OTP" },
      { text: "Access Interval Lottery Lobby\n(Win Go / Trx Hash / 5D)" },
      { text: "Select Countdown Contract\n& Stake Color / Number", bold: true, terminal: true }
    ],
    getPillars: () => [
      {
        id: "color_interval",
        title: "Pillar 1: High-Frequency Interval Rounds",
        icon: "sparkles",
        items: ["Win Go 1-Min", "Win Go 3-Min", "Win Go 5-Min", "Trx Hash Interval", "Red / Green / Violet"],
        nodes: [
          { text: "Select Interval Contract (Win Go 1M / 3M / 5M)", bold: true },
          { text: "Stake on Color (Red / Green / Violet) or Number (0-9)", bold: false },
          { text: "Countdown Freezes & Random Outcome Calculated", bold: false },
          { text: "Winning Wager Credited (2x - 9x Payout)", bold: true, terminal: true }
        ]
      },
      {
        id: "color_mlm",
        title: "Pillar 2: MLM Agency & Referral Dashboard",
        icon: "users",
        items: ["Multi-Tier Promotion Ladder", "Referral QR Code & Invite Link", "Daily Salary & Turnover Rebate"],
        nodes: [
          { text: "Access Agent Promotion Center", bold: true },
          { text: "Generate Referral Link & Commission QR Code", bold: false },
          { text: "Multi-Tier Commission Credited Daily from Subordinate Wagers", bold: true, terminal: true }
        ]
      },
      {
        id: "color_cashier",
        title: "Pillar 3: Dynamic UPI Cashier",
        icon: "creditcard",
        items: ["Dynamic UPI QR Code", "Paytm / PhonePe Merchant VPA", "Instant UTR Verification", "Direct Bank IMPS Withdrawal"],
        nodes: [
          { text: "Tap Recharge (₹100 - ₹50,000) & Generate Dynamic UPI QR", bold: true },
          { text: "Input 12-Digit Banking UTR / Ref Number", bold: false },
          { text: "Wallet Balance Updated for Bets & Direct IMPS Withdrawal", bold: true, terminal: true }
        ]
      }
    ]
  },
  {
    id: "preset_rummy_card",
    title: "Rummy & Teen Patti Table Felt",
    badge: "Multiplayer Cards",
    archetype: "RUMMY_CARD_GAMING",
    archetypeLabel: "Real-Money Card Gaming & Table Felt Platform",
    iconName: "Layers",
    description: "Points/Pool Rummy, Teen Patti cash tables, multiplayer felt games & instant KYC withdrawal.",
    getRootNodes: (domain) => [
      { text: `Access Portal / Launch Client -\n${domain}`, bold: true, terminal: true },
      { text: "Mobile OTP Login\n& Device Registration" },
      { text: "Enter Real-Money Table Lobby\n(Select Table Stake)" },
      { text: "Table Stake Deducted &\nCard Melds Verified", bold: true, terminal: true }
    ],
    getPillars: () => [
      {
        id: "card_tables",
        title: "Pillar 1: Multiplayer Card Tables",
        icon: "layers",
        items: ["Points Rummy", "Pool Rummy (101/201)", "Deals Rummy", "Teen Patti Cash", "Private Table Challenge"],
        nodes: [
          { text: "Select Game Mode (Points / Pool / Deals / Teen Patti)", bold: true },
          { text: "Join Multiplayer Table Felt (Buy-in Stake Deducted)", bold: false },
          { text: "Certified RNG Shuffling & Card Distribution", bold: false },
          { text: "Declare Valid Melds & Net Pot Credited to Winner", bold: true, terminal: true }
        ]
      },
      {
        id: "fast_felt",
        title: "Pillar 2: Fast Multiplayer Felt Games",
        icon: "gamepad",
        items: ["Dragon Tiger", "Andar Bahar", "7 Up Down", "Car Roulette", "Mines Multiplier"],
        nodes: [
          { text: "Enter Fast Multiplier Game Lobby", bold: true },
          { text: "Place Chips on Betting Positions (Andar/Bahar, Dragon/Tiger)", bold: false },
          { text: "Automated Card Draw & Instant Round Payout", bold: true, terminal: true }
        ]
      },
      {
        id: "card_cashier",
        title: "Pillar 3: Wallet Cashier & Instant Bank Payout",
        icon: "creditcard",
        items: ["UPI Instant Deposit", "PAN KYC Verification", "Direct Bank IMPS Transfer", "TDS Deducted Ledger"],
        nodes: [
          { text: "Select Deposit Amount via UPI (₹100 - ₹20,000)", bold: false },
          { text: "Mandatory KYC Verification (PAN & Bank Account)", bold: true },
          { text: "Instant IMPS Withdrawal Directly to Bank Account", bold: true, terminal: true }
        ]
      }
    ]
  },
  {
    id: "preset_sports_casino",
    title: "Dual Casino & Sportsbook Portal",
    badge: "Curacao / Offshore",
    archetype: "SPORTSBOOK_CASINO_PORTAL",
    archetypeLabel: "Online Casino & Sports Wagering Portal",
    iconName: "Dice5",
    description: "Full-spectrum offshore wagering portal with live cricket sportsbook, slots, Aviator & multi-rail cashier.",
    getRootNodes: (domain) => [
      { text: `Run URL -\n${domain} to open Web App`, bold: true, terminal: true },
      { text: "User is on Home\nPage" },
      { text: "Tap on 'Log In /\nRegistration'" },
      { text: "Dual Wagering Lobby\n(Casino & Sportsbook)", bold: true, terminal: true }
    ],
    getPillars: () => [
      {
        id: "casino_games",
        title: "Pillar 1: Casino & Instant Games",
        icon: "gamepad",
        items: ["Roulette", "Blackjack", "Aviator", "Crazy Time", "Indian Fortune", "Live Baccarat"],
        nodes: [
          { text: "Select Casino Game Vertical (Aviator, Roulette, Blackjack)", bold: true },
          { text: "Live Stream / Table Felt Display & Chip Selection", bold: false },
          { text: "Play Game (Real-Money Stake Wagered & Settled)", bold: true, terminal: true }
        ]
      },
      {
        id: "sportsbook",
        title: "Pillar 2: Sportsbook & Odds Wagering",
        icon: "trophy",
        items: ["Cricket", "Football", "Tennis", "Kabaddi", "Match Odds", "Fancy / Session"],
        nodes: [
          { text: "Select Sports Category (Cricket, Football, Tennis)", bold: true },
          { text: "Choose Betting Market (Match Odds / Fancy / Session)", bold: false },
          { text: "Odds Displayed & Stake Entered", bold: false },
          { text: "Bet Placed & Added to 'My Bets'", bold: true, terminal: true }
        ]
      },
      {
        id: "payment_cashier",
        title: "Pillar 3: Cashier & Financial Rails",
        icon: "creditcard",
        items: ["UPI", "Bank Transfer", "QR Payment", "Cryptocurrency USDT", "IMPS Withdrawal"],
        nodes: [
          { text: "Tap Wallet Balance (₹0.00) & Tap Deposit", bold: false },
          { text: "Select Deposit Amount (₹300 - ₹50,000)", bold: false },
          { text: "Choose Payment Method (UPI, QR, Bank, Crypto)", bold: true },
          { text: "Merchant UPI ID / QR Code Generated & Submit 12-Digit UTR", bold: false },
          { text: "Wallet Balance Updated (Funds Ready for Bets)", bold: true, terminal: true }
        ]
      }
    ]
  }
];

export const computeNarrativeFromFlowchart = (
  arch: string,
  label: string,
  currentPillars: Pillar[],
  currentRootNodes: WorkflowNode[],
  domain: string,
  evidence?: ExtractedEvidence
): Section54Bullet[] => {
  const cleanDomain = domain || "Target Platform";
  const legal = evidence?.legal_intelligence;
  const company = legal?.company_name;
  const license = legal?.license_number;
  const jurisdiction = legal?.jurisdiction;

  // Extract items/games from current pillars
  const gameItems: string[] = [];
  const sportsItems: string[] = [];
  const paymentItems: string[] = [];
  let hasApk = false;

  currentPillars.forEach((p) => {
    const titleLower = (p.title || "").toLowerCase();
    const idLower = (p.id || "").toLowerCase();
    const nodeTexts = (p.nodes || []).map((n) => n.text);
    const combinedTexts = [...(p.items || []), ...nodeTexts];

    if (titleLower.includes("apk") || idLower.includes("apk") || titleLower.includes("android")) {
      hasApk = true;
    }

    if (
      titleLower.includes("casino") ||
      titleLower.includes("game") ||
      idLower.includes("casino") ||
      titleLower.includes("lottery") ||
      titleLower.includes("matka") ||
      titleLower.includes("card") ||
      titleLower.includes("rummy")
    ) {
      combinedTexts.forEach((t) => {
        if (!t) return;
        const low = t.toLowerCase();
        if (!low.includes("select") && !low.includes("wager") && !low.includes("play") && !low.includes("category") && !low.includes("felt")) {
          const cleanT = t.split("\n")[0].split("(")[0].trim();
          if (cleanT && !gameItems.includes(cleanT) && cleanT.length < 35) {
            gameItems.push(cleanT);
          }
        }
      });
    }

    if (titleLower.includes("sport") || titleLower.includes("cricket") || idLower.includes("sport") || idLower.includes("exchange")) {
      combinedTexts.forEach((t) => {
        if (!t) return;
        const low = t.toLowerCase();
        if (!low.includes("choose") && !low.includes("select") && !low.includes("stake") && !low.includes("odds") && !low.includes("bet added")) {
          const cleanT = t.split("\n")[0].split("(")[0].trim();
          if (cleanT && !sportsItems.includes(cleanT) && cleanT.length < 35) {
            sportsItems.push(cleanT);
          }
        }
      });
    }

    if (
      titleLower.includes("cashier") ||
      titleLower.includes("payment") ||
      titleLower.includes("financial") ||
      idLower.includes("cashier") ||
      titleLower.includes("agent") ||
      titleLower.includes("wallet")
    ) {
      combinedTexts.forEach((t) => {
        if (!t) return;
        const low = t.toLowerCase();
        if (!low.includes("tap") && !low.includes("wallet balance") && !low.includes("submit") && !low.includes("route")) {
          const cleanT = t.split("\n")[0].split("(")[0].trim();
          if (cleanT && !paymentItems.includes(cleanT) && cleanT.length < 35) {
            paymentItems.push(cleanT);
          }
        }
      });
    }
  });

  // Check root nodes for APK
  currentRootNodes.forEach((rn) => {
    const textLow = (rn.text || "").toLowerCase();
    if (textLow.includes("apk") || textLow.includes("android")) {
      hasApk = true;
    }
  });

  // 1. Architecture & Infrastructure
  let archDesc = "";
  if (company) {
    archDesc = `The investigated target ${cleanDomain} functions as an active wagering platform operated by corporate entity ${company}${license ? ` under License ${license}` : ""}${jurisdiction ? ` (${jurisdiction})` : ""}, deployed on cloud infrastructure.`;
  } else if (hasApk) {
    archDesc = `The investigated target ${cleanDomain} operates as a dedicated mobile application distribution and onboarding portal, distributing native Android packages (.apk) to bypass official app store restrictions.`;
  } else if (arch === "BETTING_EXCHANGE") {
    archDesc = `The investigated target ${cleanDomain} functions as an active sports betting exchange and live casino mirror deployment, featuring peer-to-peer back/lay trading grids.`;
  } else if (arch === "SATTA_MATKA") {
    archDesc = `The investigated portal ${cleanDomain} functions as a real-time Satta Matka outcome broadcasting and WhatsApp agent booking network.`;
  } else if (arch === "COLOR_PREDICTION_LOTTERY") {
    archDesc = `The investigated portal ${cleanDomain} operates as a high-frequency interval lottery and color prediction contract platform with automated round countdowns and MLM referral hierarchies.`;
  } else if (arch === "RUMMY_CARD_GAMING") {
    archDesc = `The investigated platform ${cleanDomain} functions as a real-money card gaming and table felt application, facilitating multiplayer tournaments with real-time pot distribution.`;
  } else if (currentPillars.length === 0) {
    archDesc = `The investigated target ${cleanDomain} was inspected via automated HTTP/web crawling protocols. The landing domain did not exhibit unauthenticated real-money wagering engines.`;
  } else {
    archDesc = `The investigated target ${cleanDomain} operates as an online money gaming portal, structured into ${currentPillars.length} distinct functional verticals.`;
  }

  // 2. User Interface & Game Types
  let gamesDesc = "";
  if (currentPillars.length === 0) {
    gamesDesc = "Automated DOM and OCR telemetry did not detect verified online casino games or sportsbook fixtures on the initial access layer.";
  } else if (gameItems.length > 0 && sportsItems.length > 0) {
    gamesDesc = `The user interface provides dual access to verified gaming verticals: Online Casino (${gameItems.slice(0, 4).join(", ")}) and Sportsbook Wagering (${sportsItems.slice(0, 4).join(", ")}).`;
  } else if (gameItems.length > 0) {
    gamesDesc = `The platform interface provides direct access to real-money game titles including ${gameItems.slice(0, 5).join(", ")}, with real-time outcome determination.`;
  } else if (sportsItems.length > 0) {
    gamesDesc = `The platform interface provides active sports betting and live odds feeds across ${sportsItems.slice(0, 5).join(", ")}, with integrated betslip management.`;
  } else {
    gamesDesc = `Provides structured wagering interfaces across ${currentPillars.map((p) => p.title.replace(/^Pillar \d+:\s*/, "")).join(", ")}.`;
  }

  // 3. Payment & Cashier Gateway
  let payDesc = "";
  const paymentList = paymentItems.length > 0 ? paymentItems.slice(0, 4).join(", ") : (evidence?.payment_methods?.join(", ") || "UPI and Bank Transfer");
  if (currentPillars.length === 0) {
    payDesc = "No direct public banking rails, merchant UPI VPAs, or dynamic payment QR codes were exposed on the landing interface prior to authenticated access.";
  } else if (arch === "SATTA_MATKA") {
    payDesc = `Wagering stakes and prize settlements are managed via direct P2P UPI transfers and WhatsApp Khaiwal desks, with winning payouts disbursed at 90x-95x ratios.`;
  } else if (arch === "BETTING_EXCHANGE") {
    payDesc = `User ledger credits (points) are provisioned through master bookmaker accounts and agent channels utilizing ${paymentList}, requiring UTR confirmation to top up user balance.`;
  } else {
    payDesc = `Financial cashier routing supports integrated Indian rails (${paymentList}) with observed limits of ${evidence?.deposit_limits || "₹300 - ₹50,000"}, requiring transaction confirmation to credit balance.`;
  }

  // 4. Core Engine & Settlement
  let engineDesc = "";
  if (currentPillars.length === 0) {
    engineDesc = "Awaiting manual analyst curation in Analyst Studio to determine whether the target operates as an invitation-only betting club, affiliate conduit, or requires specific credentials.";
  } else if (hasApk) {
    engineDesc = "The technical distribution pipeline links web-based APK delivery with native mobile client telemetry, tracking user installations and initial deposit conversions.";
  } else if (arch === "COLOR_PREDICTION_LOTTERY") {
    engineDesc = "Draw intervals and outcome settlements are governed by automated RNG countdowns or blockchain transaction hashes, with commissions calculated across multi-level agent tiers.";
  } else if (arch === "RUMMY_CARD_GAMING") {
    engineDesc = "Multiplayer matching, card distributions, and prize declarations are governed by certified RNG shuffling algorithms, settling net winnings to player wallets after rake deduction.";
  } else {
    engineDesc = `All stakes, real-time odds, and outcome settlements are managed centrally via the platform engine as mapped in the Section 5.4 architecture flowchart below.`;
  }

  return [
    { title: "Architecture & Infrastructure", description: archDesc },
    { title: "User Interface & Verified Game Verticals", description: gamesDesc },
    { title: "Payment & Cashier Gateway", description: payDesc },
    { title: "Core Engine & Operational Workflow", description: engineDesc }
  ];
};

export function WorkflowDiagramTab({
  taskId,
  summaryData,
}: {
  taskId: string | null;
  summaryData?: any;
}) {
  const activeTaskId = taskId || summaryData?.task_id || summaryData?.id || "172";
  const [data, setData] = useState<WorkflowDiagramData | null>(null);
  const [loading, setLoading] = useState(true);
  const [isRegenerating, setIsRegenerating] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isResetting, setIsResetting] = useState(false);
  const [copiedNarrative, setCopiedNarrative] = useState(false);
  const [zoom, setZoom] = useState(100);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [cacheKey, setCacheKey] = useState<number>(() => Date.now());
  const containerRef = useRef<HTMLDivElement>(null);

  // Studio Mode State
  const [viewMode, setViewMode] = useState<"studio" | "canvas">("studio");
  const [showEvidenceInspector, setShowEvidenceInspector] = useState(true);
  const [isApproved, setIsApproved] = useState(false);
  const [approvedAt, setApprovedAt] = useState<string | null>(null);
  const [approvedBy, setApprovedBy] = useState<string | null>(null);
  const [selectedArchetype, setSelectedArchetype] = useState<string>("AUTO");
  const [isSwitchingArchetype, setIsSwitchingArchetype] = useState(false);
  const [archetypeLabel, setArchetypeLabel] = useState<string>("");
  const [rootNodes, setRootNodes] = useState<WorkflowNode[]>([]);
  const [pillars, setPillars] = useState<Pillar[]>([]);
  const [section54Bullets, setSection54Bullets] = useState<Section54Bullet[]>([]);
  const [activePillarIdx, setActivePillarIdx] = useState<number>(0);
  const [expandedPillars, setExpandedPillars] = useState<Record<number, boolean>>({ 0: true, 1: true, 2: true });
  const [autoSyncNarrative, setAutoSyncNarrative] = useState<boolean>(true);
  const [narrativeIsManual, setNarrativeIsManual] = useState<boolean>(false);

  const syncStateFromData = (diagramData: WorkflowDiagramData) => {
    setData(diagramData);
    setIsApproved(!!diagramData.is_approved);
    setApprovedAt(diagramData.approved_at || null);
    setApprovedBy(diagramData.approved_by || null);
    setSelectedArchetype(diagramData.archetype || "AUTO");
    setArchetypeLabel(diagramData.archetype_label || "Online Casino & Sports Wagering Portal");

    if (Array.isArray(diagramData.root_nodes) && diagramData.root_nodes.length > 0) {
      setRootNodes(diagramData.root_nodes);
    } else {
      setRootNodes([
        { text: `Run URL -\n${diagramData.domain || "target"} to open Web App`, bold: true, terminal: true },
        { text: "User is on Home\nPage" },
        { text: "Tap on 'Log In /\nRegistration'" },
        { text: "Game launch home\nscreen (Lobby)", bold: true, terminal: true }
      ]);
    }

    if (Array.isArray(diagramData.pillars) && diagramData.pillars.length > 0) {
      const formattedPillars = diagramData.pillars.map((p: any, idx: number) => ({
        id: p.id || `pillar_${idx}`,
        title: p.title || `Pillar ${idx + 1}`,
        icon: p.icon || (idx === 0 ? "gamepad" : idx === 1 ? "trophy" : "creditcard"),
        items: p.items || [],
        nodes: Array.isArray(p.nodes) && p.nodes.length > 0
          ? p.nodes
          : (Array.isArray(p.items) ? p.items.map((it: string) => ({ text: it, bold: false })) : [])
      }));
      setPillars(formattedPillars);
    } else {
      // ELIMINATE REPETITIVE FAKE 3-PILLAR FALLBACK!
      setPillars([]);
    }

    if (Array.isArray(diagramData.section_5_4_bullets) && diagramData.section_5_4_bullets.length > 0) {
      setSection54Bullets(diagramData.section_5_4_bullets);
    } else {
      setSection54Bullets([
        {
          title: "Architecture & Infrastructure",
          description: `The investigated target ${diagramData.domain} was inspected via automated web protocols.`
        },
        {
          title: "Content & Wagering Discovery",
          description: "No automated casino or sportsbook modules were detected on the landing interface."
        },
        {
          title: "Payment & Cashier Gateway",
          description: "No direct cashier rails or merchant VPAs were identified on the landing page."
        },
        {
          title: "Analyst Verification Status",
          description: "Awaiting analyst verification and component configuration in Analyst Studio."
        }
      ]);
    }
  };

  const fetchDiagramData = async (force: boolean = false, reset: boolean = false) => {
    try {
      if (reset) setIsResetting(true);
      else if (force) setIsRegenerating(true);
      else setLoading(true);

      const params = new URLSearchParams();
      if (force) params.set("regenerate", "true");
      if (reset) params.set("reset", "true");

      const url = `/api/tasks/${activeTaskId}/workflow-diagram${params.toString() ? `?${params.toString()}` : ""}`;
      const res = await axios.get<WorkflowDiagramData>(url);
      syncStateFromData(res.data);
      setCacheKey(Date.now());

      if (reset) {
        toast.success("Reverted to automated crawler baseline components.");
      } else if (force) {
        toast.success("Workflow diagram re-analyzed matching official Section 5.4 format!");
      }
    } catch (err: any) {
      console.error("Failed to load workflow diagram:", err);
      toast.error("Workflow diagram temporarily unavailable");
    } finally {
      setLoading(false);
      setIsRegenerating(false);
      setIsResetting(false);
    }
  };

  useEffect(() => {
    fetchDiagramData(false);
  }, [activeTaskId]);

  // Real-time synchronization: when pillars, root nodes, or archetype change, auto-update Section 5.4 bullets
  useEffect(() => {
    if (!autoSyncNarrative || narrativeIsManual || loading || !data) return;
    const cleanDomain = data.domain || "target.com";
    const updatedBullets = computeNarrativeFromFlowchart(
      selectedArchetype,
      archetypeLabel,
      pillars,
      rootNodes,
      cleanDomain,
      data.extracted_evidence
    );
    setSection54Bullets(updatedBullets);
  }, [pillars, rootNodes, selectedArchetype, archetypeLabel, autoSyncNarrative, narrativeIsManual]);

  const handleArchetypeSelect = async (archetypeId: string) => {
    setSelectedArchetype(archetypeId);
    setIsSwitchingArchetype(true);
    try {
      const params = new URLSearchParams();
      if (archetypeId === "AUTO") {
        params.set("reset", "true");
        params.set("regenerate", "true");
      } else {
        params.set("archetype", archetypeId);
        params.set("regenerate", "true");
      }
      const url = `/api/tasks/${activeTaskId}/workflow-diagram?${params.toString()}`;
      const res = await axios.get<WorkflowDiagramData>(url);
      syncStateFromData(res.data);
      setCacheKey(Date.now());
      const selectedOpt = ARCHETYPE_OPTIONS.find((o) => o.id === archetypeId);
      toast.success(`⚡ Switched to "${selectedOpt?.label || archetypeId}" architecture model!`);
    } catch (err: any) {
      console.error("Failed to switch archetype:", err);
      toast.error("Failed to switch architecture preset: " + (err.response?.data?.detail || err.message));
    } finally {
      setIsSwitchingArchetype(false);
    }
  };

  const handleApplyExtractedEvidence = () => {
    const ev = data?.extracted_evidence;
    if (!ev) {
      toast.info("No extracted evidence available for this task.");
      return;
    }

    const games = ev.sample_game_titles || ev.detected_casinos || [];
    const sports = ev.detected_sports || [];
    const payments = ev.payment_methods || ["UPI", "Bank Transfer", "Cryptocurrency"];
    const apks = ev.apks || [];
    const legal = ev.legal_intelligence || {};
    const company = legal.company_name;
    const license = legal.license_number;

    // 1. Rebuild Root Nodes based on true target domain & access flow
    const cleanDomain = ev.domain || data?.domain || "Target Platform";
    const newRootNodes: WorkflowNode[] = [
      { text: `Run URL -\n${cleanDomain} to open Web App`, bold: true, terminal: true },
      { text: "User Lands on Platform\nHomepage / App Interface" },
      { text: "Evaluate KYC / Auth &\nLobby Navigation" },
      { text: `Interactive Lobby Launch\n(${games.length > 0 ? `${games.length} Games Detected` : "Catalog Active"})`, bold: true, terminal: true }
    ];
    setRootNodes(newRootNodes);

    // 2. Rebuild Pillars strictly based on truth-in-evidence
    const newPillars: Pillar[] = [];

    // Pillar 1: Casino / Instant Games (if games exist or non-sports site)
    if (games.length > 0 || sports.length === 0) {
      const casinoNodes: WorkflowNode[] = [
        { text: "Select Casino Category", bold: false }
      ];
      if (games.length > 0) {
        games.slice(0, 4).forEach((g, idx) => {
          casinoNodes.push({ text: `${g} (Live / Instant)`, bold: idx === 0 });
        });
      } else {
        casinoNodes.push({ text: "Catalog Games / Slots", bold: false });
      }
      casinoNodes.push({ text: "Play Game\n(Real Money Wager)", bold: true, terminal: true });

      newPillars.push({
        id: "casino",
        title: "Pillar 1: Casino & Instant Games",
        icon: "gamepad",
        nodes: casinoNodes
      });
    }

    // Pillar 2: Sportsbook (if sports exist or dual platform)
    if (sports.length > 0 || newPillars.length === 0) {
      const sportsLabel = sports.length > 0 ? sports.slice(0, 3).join(" / ") : "Cricket / Football";
      newPillars.push({
        id: "sports",
        title: `Pillar ${newPillars.length + 1}: Sportsbook & Odds Wagering`,
        icon: "trophy",
        nodes: [
          { text: `Select Category (${sportsLabel})`, bold: true },
          { text: "Choose Match Odds / Session Market", bold: false },
          { text: "Odds Displayed & Stake Entered", bold: false },
          { text: "Bet Added to 'My Bets'", bold: true, terminal: true }
        ]
      });
    }

    // Pillar 3: Cashier & Financial Rails
    const railLabel = payments.slice(0, 3).join(" / ") || "Dynamic UPI QR";
    newPillars.push({
      id: "cashier",
      title: `Pillar ${newPillars.length + 1}: Cashier & Financial Rails`,
      icon: "creditcard",
      nodes: [
        { text: "Tap Cashier / Wallet & Deposit", bold: false },
        { text: `Route Payment via ${railLabel}`, bold: true },
        { text: "Submit 12-Digit Banking UTR Number", bold: false },
        { text: `Wallet Balance Credited (${ev.deposit_limits || "₹ Real-Money Ready"})`, bold: true, terminal: true }
      ]
    });

    // If APKs were legitimately harvested, append APK distribution pillar
    if (apks.length > 0) {
      newPillars.push({
        id: "apk",
        title: `Pillar ${newPillars.length + 1}: Android APK Package Delivery`,
        icon: "smartphone",
        nodes: [
          { text: `Download Signed APK (${apks[0].file_name || "App Package"})`, bold: true },
          { text: "Bypass Google Play Protect / Unknown Sources", bold: false },
          { text: "Launch Native Android Interface", bold: true, terminal: true }
        ]
      });
    }

    setPillars(newPillars);

    // 3. Update Banner Label
    let newLabel = "Online Casino & Sports Wagering Portal";
    if (games.length > 0 && sports.length === 0) {
      newLabel = "Online Casino & Instant Gaming Portal";
    } else if (sports.length > 0 && games.length === 0) {
      newLabel = "Sportsbook & Live Odds Wagering Portal";
    } else if (apks.length > 0) {
      newLabel = "Mobile APK Wagering & Distribution Portal";
    }
    setArchetypeLabel(newLabel);

    // 4. Update Section 5.4 Narrative bullets
    const newBullets = computeNarrativeFromFlowchart(
      selectedArchetype !== "AUTO" ? selectedArchetype : (data?.archetype || "GENERIC_WAGERING_PLATFORM"),
      newLabel,
      newPillars,
      newRootNodes,
      cleanDomain,
      ev
    );
    setSection54Bullets(newBullets);
    setAutoSyncNarrative(true);
    setNarrativeIsManual(false);

    toast.success(`✨ Synchronized flowchart with verified crawler evidence! (${games.length} Games, ${sports.length} Sports, ${apks.length} APKs)`);
  };

  const handleApplyPresetTemplate = (preset: FullPresetTemplate) => {
    const domain = data?.domain || "target.com";
    setSelectedArchetype(preset.archetype);
    setArchetypeLabel(preset.archetypeLabel);
    const newRoot = preset.getRootNodes(domain);
    const newPillars = preset.getPillars();
    setRootNodes(newRoot);
    setPillars(newPillars);

    const updatedBullets = computeNarrativeFromFlowchart(
      preset.archetype,
      preset.archetypeLabel,
      newPillars,
      newRoot,
      domain,
      data?.extracted_evidence
    );
    setSection54Bullets(updatedBullets);
    setAutoSyncNarrative(true);
    setNarrativeIsManual(false);

    toast.success(`✨ Applied "${preset.title}" preset template with synchronized Section 5.4 legal narrative!`);
  };

  const handleRecomputeNarrative = () => {
    const domain = data?.domain || "target.com";
    const updatedBullets = computeNarrativeFromFlowchart(
      selectedArchetype,
      archetypeLabel,
      pillars,
      rootNodes,
      domain,
      data?.extracted_evidence
    );
    setSection54Bullets(updatedBullets);
    setAutoSyncNarrative(true);
    setNarrativeIsManual(false);
    toast.success("✨ Re-synchronized Section 5.4 legal narrative with current flowchart components!");
  };

  const handleSaveCustomSpec = async (approve: boolean = false) => {
    setIsSaving(true);
    try {
      const payload = {
        archetype: selectedArchetype !== "AUTO" ? selectedArchetype : (data?.archetype || "GENERIC_WAGERING_PLATFORM"),
        archetype_label: archetypeLabel,
        root_nodes: rootNodes,
        pillars: pillars,
        section_5_4_bullets: section54Bullets,
        sync_narrative: autoSyncNarrative && !narrativeIsManual,
        is_approved: approve || isApproved,
        approved_by: approve ? "Analyst (Verified)" : (data?.approved_by || "Analyst")
      };
      const res = await axios.post(`/api/tasks/${activeTaskId}/workflow-diagram`, payload);
      syncStateFromData(res.data);
      setCacheKey(Date.now());
      if (approve) {
        toast.success("✔ Workflow diagram officially approved & locked for Section 5.4 court report!");
      } else {
        toast.success("⚡ Workflow diagram compiled & synced directly into Section 5.4 court report!");
      }
    } catch (err: any) {
      console.error("Save custom diagram failed:", err);
      toast.error("Failed to save & compile diagram: " + (err.response?.data?.detail || err.message));
    } finally {
      setIsSaving(false);
    }
  };

  const handleDownload = () => {
    if (!data?.diagram_url) return;
    const link = document.createElement("a");
    link.href = `${data.diagram_url}?_cb=${cacheKey}`;
    link.download = `${data.domain || `task_${activeTaskId}`}_workflow_diagram_ANN07.png`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    toast.success("Downloading 300 DPI high-resolution architecture diagram");
  };

  const handleDownloadDrawio = () => {
    const drawioUrl = `/outputs/${activeTaskId}/workflow_diagram.drawio`;
    const link = document.createElement("a");
    link.href = `${drawioUrl}?_cb=${cacheKey}`;
    link.download = `${data?.domain || `task_${activeTaskId}`}_architecture.drawio`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    toast.success("Downloading editable draw.io XML file (open in app.diagrams.net)");
  };

  const handleCopyNarrative = () => {
    if (!section54Bullets || section54Bullets.length === 0) return;
    const text = section54Bullets
      .map((b) => `* **${b.title}:** ${b.description}`)
      .join("\n\n");
    navigator.clipboard.writeText(text);
    setCopiedNarrative(true);
    toast.success("Section 5.4 Technical Architecture narrative copied to clipboard!");
    setTimeout(() => setCopiedNarrative(false), 2000);
  };

  // Node editing handlers
  const updateRootNode = (index: number, field: keyof WorkflowNode, value: any) => {
    setRootNodes((prev) => {
      const updated = [...prev];
      updated[index] = { ...updated[index], [field]: value };
      return updated;
    });
  };

  const addRootNode = () => {
    setRootNodes((prev) => [
      ...prev,
      { text: "New Journey Step", bold: false, terminal: false }
    ]);
  };

  const removeRootNode = (index: number) => {
    if (rootNodes.length <= 1) {
      toast.error("At least one initial access step is required.");
      return;
    }
    setRootNodes((prev) => prev.filter((_, i) => i !== index));
  };

  const moveRootNode = (index: number, direction: "up" | "down") => {
    const targetIdx = direction === "up" ? index - 1 : index + 1;
    if (targetIdx < 0 || targetIdx >= rootNodes.length) return;
    setRootNodes((prev) => {
      const updated = [...prev];
      const temp = updated[index];
      updated[index] = updated[targetIdx];
      updated[targetIdx] = temp;
      return updated;
    });
  };

  // Pillar editing handlers
  const updatePillarTitle = (pillarIdx: number, title: string) => {
    setPillars((prev) => {
      const updated = [...prev];
      updated[pillarIdx] = { ...updated[pillarIdx], title };
      return updated;
    });
  };

  const addPillar = () => {
    const newIdx = pillars.length + 1;
    setPillars((prev) => [
      ...prev,
      {
        id: `pillar_${Date.now()}`,
        title: `Pillar ${newIdx}: Custom Vertical`,
        icon: "gamepad",
        nodes: [
          { text: "Select Sub-Product", bold: false },
          { text: "Wager or Action Placed", bold: true, terminal: true }
        ]
      }
    ]);
    setExpandedPillars((prev) => ({ ...prev, [pillars.length]: true }));
    setActivePillarIdx(pillars.length);
  };

  const removePillar = (pillarIdx: number) => {
    if (pillars.length <= 1) {
      toast.error("At least one functional pillar is required for Section 5.4.");
      return;
    }
    setPillars((prev) => prev.filter((_, i) => i !== pillarIdx));
    if (activePillarIdx >= pillarIdx) {
      setActivePillarIdx(Math.max(0, activePillarIdx - 1));
    }
  };

  const updatePillarNode = (pillarIdx: number, nodeIdx: number, field: keyof WorkflowNode, value: any) => {
    setPillars((prev) => {
      const updated = [...prev];
      const currentNodes = [...updated[pillarIdx].nodes];
      currentNodes[nodeIdx] = { ...currentNodes[nodeIdx], [field]: value };
      updated[pillarIdx] = { ...updated[pillarIdx], nodes: currentNodes };
      return updated;
    });
  };

  const addPillarNode = (pillarIdx: number, presetText?: string, isBold: boolean = false, isTerminal: boolean = false) => {
    setPillars((prev) => {
      const updated = [...prev];
      const currentNodes = [...updated[pillarIdx].nodes];
      currentNodes.push({
        text: presetText || "New Operational Step",
        bold: isBold,
        terminal: isTerminal
      });
      updated[pillarIdx] = { ...updated[pillarIdx], nodes: currentNodes };
      return updated;
    });
  };

  const removePillarNode = (pillarIdx: number, nodeIdx: number) => {
    setPillars((prev) => {
      const updated = [...prev];
      const currentNodes = updated[pillarIdx].nodes.filter((_, i) => i !== nodeIdx);
      updated[pillarIdx] = { ...updated[pillarIdx], nodes: currentNodes };
      return updated;
    });
  };

  const movePillarNode = (pillarIdx: number, nodeIdx: number, direction: "up" | "down") => {
    const targetIdx = direction === "up" ? nodeIdx - 1 : nodeIdx + 1;
    const currentNodes = pillars[pillarIdx].nodes;
    if (targetIdx < 0 || targetIdx >= currentNodes.length) return;
    setPillars((prev) => {
      const updated = [...prev];
      const nodes = [...updated[pillarIdx].nodes];
      const temp = nodes[nodeIdx];
      nodes[nodeIdx] = nodes[targetIdx];
      nodes[targetIdx] = temp;
      updated[pillarIdx] = { ...updated[pillarIdx], nodes };
      return updated;
    });
  };

  // Quick preset chip click
  const handleQuickPresetClick = (preset: typeof QUICK_PRESETS[0]) => {
    // Determine best target pillar
    let targetIdx = activePillarIdx;
    if (preset.targetType === "casino") {
      const casinoIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("casino") || p.title.toLowerCase().includes("game"));
      if (casinoIdx !== -1) targetIdx = casinoIdx;
    } else if (preset.targetType === "sports") {
      const sportsIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("sports") || p.title.toLowerCase().includes("book"));
      if (sportsIdx !== -1) targetIdx = sportsIdx;
    } else if (preset.targetType === "cashier") {
      const cashIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("cash") || p.title.toLowerCase().includes("pay") || p.title.toLowerCase().includes("financial") || p.title.toLowerCase().includes("monetization"));
      if (cashIdx !== -1) targetIdx = cashIdx;
    } else if (preset.targetType === "social") {
      const socialIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("video") || p.title.toLowerCase().includes("referral") || p.title.toLowerCase().includes("funnel") || p.title.toLowerCase().includes("telemetry"));
      if (socialIdx !== -1) targetIdx = socialIdx;
    } else if (preset.targetType === "lottery") {
      const lotIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("lottery") || p.title.toLowerCase().includes("color") || p.title.toLowerCase().includes("contract"));
      if (lotIdx !== -1) targetIdx = lotIdx;
    } else if (preset.targetType === "affiliate") {
      const affIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("review") || p.title.toLowerCase().includes("referral") || p.title.toLowerCase().includes("funnel"));
      if (affIdx !== -1) targetIdx = affIdx;
    } else if (preset.targetType === "satta") {
      const sattaIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("satta") || p.title.toLowerCase().includes("bazaar") || p.title.toLowerCase().includes("khaiwal"));
      if (sattaIdx !== -1) targetIdx = sattaIdx;
    }

    addPillarNode(targetIdx, preset.text, preset.bold, preset.terminal);
    setActivePillarIdx(targetIdx);
    setExpandedPillars((prev) => ({ ...prev, [targetIdx]: true }));
    toast.success(`Added "${preset.text}" to ${pillars[targetIdx]?.title || `Pillar ${targetIdx + 1}`}`);
  };

  // Narrative bullet updater
  const updateNarrativeBullet = (idx: number, field: "title" | "description", val: string) => {
    setNarrativeIsManual(true);
    setAutoSyncNarrative(false);
    setSection54Bullets((prev) => {
      const updated = [...prev];
      updated[idx] = { ...updated[idx], [field]: val };
      return updated;
    });
  };

  const handleResetZoom = () => setZoom(100);
  const handleZoomIn = () => setZoom((prev) => Math.min(prev + 20, 200));
  const handleZoomOut = () => setZoom((prev) => Math.max(prev - 20, 60));

  const toggleFullscreen = () => {
    if (!containerRef.current) return;
    if (!isFullscreen) {
      if (containerRef.current.requestFullscreen) {
        containerRef.current.requestFullscreen();
      }
      setIsFullscreen(true);
    } else {
      if (document.exitFullscreen) {
        document.exitFullscreen();
      }
      setIsFullscreen(false);
    }
  };

  const extractedEvidence = data?.extracted_evidence;

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-1 py-4">
      {/* 1. Header Banner & Mode Controls */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs transition-all">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2.5 flex-wrap">
              <span className="p-2 bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 rounded-xl">
                <Workflow className="w-5 h-5" />
              </span>
              <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                Workflow Diagram & Technical Architecture Studio
              </h2>
              <span className="text-xs px-2.5 py-1 rounded-full font-bold bg-emerald-100 text-emerald-800 dark:bg-emerald-900/60 dark:text-emerald-300 border border-emerald-300/60 dark:border-emerald-700/60">
                ANN-07 Evidentiary Standard
              </span>
              <span className="text-xs px-2.5 py-1 rounded-full font-medium bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                Section 5.4 Compliant
              </span>
              {isApproved ? (
                <span className="text-xs px-2.5 py-1 rounded-full font-bold bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-400/80 flex items-center gap-1">
                  <CheckCircle className="w-3 h-3 text-emerald-600 dark:text-emerald-400" /> Court Approved
                </span>
              ) : (
                <span className="text-xs px-2.5 py-1 rounded-full font-semibold bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300 border border-amber-300/80 flex items-center gap-1">
                  <AlertCircle className="w-3 h-3 text-amber-600" /> Pending Review
                </span>
              )}
              {data?.is_customized ? (
                <span className="text-xs px-2.5 py-1 rounded-full font-bold bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300 border border-indigo-300/80 dark:border-indigo-700/80 flex items-center gap-1">
                  <SlidersHorizontal className="w-3 h-3 text-indigo-600" /> Analyst Customized
                </span>
              ) : (
                <span className="text-xs px-2.5 py-1 rounded-full font-medium bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                  Automated Baseline
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed max-w-3xl">
              Official Technical Architecture & Navigational Workflow Builder for <strong className="text-slate-800 dark:text-slate-200">{data?.domain || "Target Site"}</strong>. Review crawler-captured components, add custom steps found during manual verification, and compile the 300-DPI court diagram and Draw.io XML with one click.
            </p>
          </div>

          {/* View Mode & Export Toolbar */}
          <div className="flex items-center gap-2 shrink-0 flex-wrap">
            <div className="bg-slate-100 dark:bg-slate-800/80 p-1 rounded-xl flex items-center border border-slate-200/80 dark:border-slate-700/80 mr-1">
              <button
                type="button"
                onClick={() => setViewMode("studio")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  viewMode === "studio"
                    ? "bg-white dark:bg-slate-900 text-emerald-600 dark:text-emerald-400 shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100"
                }`}
              >
                <Wrench className="w-3.5 h-3.5" />
                <span>Analyst Studio</span>
              </button>
              <button
                type="button"
                onClick={() => setViewMode("canvas")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  viewMode === "canvas"
                    ? "bg-white dark:bg-slate-900 text-emerald-600 dark:text-emerald-400 shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100"
                }`}
              >
                <Eye className="w-3.5 h-3.5" />
                <span>Canvas Preview</span>
              </button>
            </div>

            <Button
              variant="outline"
              size="sm"
              onClick={handleDownloadDrawio}
              disabled={loading}
              className="text-xs font-semibold gap-1.5 cursor-pointer rounded-xl border-emerald-300 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/50"
              title="Download editable XML file to customize in draw.io / app.diagrams.net"
            >
              <FileCode className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Draw.io XML</span>
            </Button>

            <Button
              variant="default"
              size="sm"
              onClick={handleDownload}
              disabled={loading || !data?.diagram_url}
              className="text-xs font-semibold gap-1.5 cursor-pointer rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Download 300 DPI</span>
            </Button>
          </div>
        </div>

        {/* 2. Reassessment & Compliance Context Card */}
        <div className="mt-4 p-3.5 bg-emerald-50/70 dark:bg-emerald-950/30 border border-emerald-200/80 dark:border-emerald-900/50 rounded-xl flex items-start justify-between gap-3 flex-wrap">
          <div className="flex items-start gap-2.5 max-w-4xl">
            <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0 mt-0.5" />
            <div className="text-xs leading-relaxed text-emerald-900 dark:text-emerald-200">
              <span className="font-bold">Section 5.4 Architecture Verification: </span>
              Ensures all captured functional components (Casino, Sportsbook, Cashier Rails) accurately reflect the target website, with automatic synchronization into Section 5.4 of the generated report.
            </div>
          </div>
          {data?.is_customized && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => fetchDiagramData(false, true)}
              disabled={isResetting || loading}
              className="text-xs text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 gap-1.5 h-8 px-2.5 cursor-pointer"
              title="Discard analyst modifications and revert back to raw crawler extraction"
            >
              <Undo2 className={`w-3.5 h-3.5 ${isResetting ? "animate-spin" : ""}`} />
              <span>Reset to Defaults</span>
            </Button>
          )}
        </div>
      </div>

      {/* VIEW MODE 1: ANALYST STUDIO (COMPONENT EDITOR + LIVE SYNC PREVIEW) */}
      {viewMode === "studio" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* LEFT COLUMN: COMPONENT EDITOR (7 COLS) */}
          <div className="lg:col-span-7 space-y-6">
            {/* EVIDENCE INSPECTOR: CRAWLER EXTRACTED EVIDENCE & ARCHITECTURE BASELINE */}
            {extractedEvidence && (
              <div className="bg-gradient-to-br from-slate-900 via-slate-900 to-emerald-950/40 text-white rounded-2xl border border-emerald-900/60 p-5 shadow-lg space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-emerald-900/50 pb-3">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="p-1.5 rounded-lg bg-emerald-500/20 text-emerald-400">
                        <Compass className="w-4 h-4" />
                      </span>
                      <h3 className="text-sm font-bold text-slate-100 flex items-center gap-2">
                        Framework Extracted Forensic Evidence & Baseline
                      </h3>
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-900/60 text-emerald-300 border border-emerald-700/60 font-semibold">
                        {extractedEvidence.sample_game_titles?.length || 0} Games | {extractedEvidence.apks?.length || 0} APKs
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-300 leading-relaxed">
                      Review forensic findings captured by crawler engine (DOM, OCR, network). Deselect false positives or sync directly into the flowchart.
                    </p>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <Button
                      size="sm"
                      onClick={handleApplyExtractedEvidence}
                      className="bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold gap-1.5 px-3 py-1.5 h-8 rounded-xl shadow cursor-pointer border border-emerald-400/40"
                      title="Automatically populate flowchart pillars & nodes using these verified findings"
                    >
                      <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                      <span>Sync Flowchart from Evidence</span>
                    </Button>
                    <button
                      type="button"
                      onClick={() => setShowEvidenceInspector(!showEvidenceInspector)}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-all cursor-pointer"
                      title={showEvidenceInspector ? "Collapse Evidence" : "Expand Evidence"}
                    >
                      {showEvidenceInspector ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    </button>
                  </div>
                </div>

                {showEvidenceInspector && (
                  <div className="space-y-4 pt-1">
                    {/* Evidence Grid: 4 columns on desktop */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      {/* Card 1: Verified Game Titles */}
                      <div className="p-3 bg-slate-800/80 rounded-xl border border-slate-700/80 space-y-2">
                        <div className="flex items-center justify-between text-xs font-semibold text-slate-200">
                          <span className="flex items-center gap-1.5 text-emerald-400">
                            <Gamepad2 className="w-3.5 h-3.5" />
                            Extracted Casino & Instant Games
                          </span>
                          <span className="text-[10px] text-slate-400">
                            {extractedEvidence.sample_game_titles?.length || 0} Detected
                          </span>
                        </div>
                        {extractedEvidence.sample_game_titles && extractedEvidence.sample_game_titles.length > 0 ? (
                          <div className="flex flex-wrap gap-1.5">
                            {extractedEvidence.sample_game_titles.map((title, gIdx) => (
                              <button
                                key={gIdx}
                                type="button"
                                onClick={() => {
                                  const casinoIdx = pillars.findIndex(p => p.title.toLowerCase().includes("casino") || p.title.toLowerCase().includes("game"));
                                  const target = casinoIdx !== -1 ? casinoIdx : 0;
                                  addPillarNode(target, `${title} (Live / Instant)`, true, false);
                                  toast.success(`Added "${title}" to ${pillars[target]?.title || "Pillar 1"}`);
                                }}
                                className="text-[11px] px-2 py-0.5 rounded-md bg-emerald-950/70 hover:bg-emerald-900 text-emerald-300 border border-emerald-800/60 transition-all cursor-pointer flex items-center gap-1 group"
                                title="Click to add this game into Pillar 1"
                              >
                                <span>{title}</span>
                                <Plus className="w-2.5 h-2.5 text-emerald-400 opacity-60 group-hover:opacity-100" />
                              </button>
                            ))}
                          </div>
                        ) : (
                          <p className="text-[11px] text-slate-400 italic">
                            No specific casino game titles detected in DOM / OCR telemetry.
                          </p>
                        )}
                      </div>

                      {/* Card 2: Sports Wagering Markets */}
                      <div className="p-3 bg-slate-800/80 rounded-xl border border-slate-700/80 space-y-2">
                        <div className="flex items-center justify-between text-xs font-semibold text-slate-200">
                          <span className="flex items-center gap-1.5 text-amber-400">
                            <Trophy className="w-3.5 h-3.5" />
                            Detected Sports Markets
                          </span>
                          <span className="text-[10px] text-slate-400">
                            {extractedEvidence.detected_sports?.length || 0} Categories
                          </span>
                        </div>
                        {extractedEvidence.detected_sports && extractedEvidence.detected_sports.length > 0 ? (
                          <div className="flex flex-wrap gap-1.5">
                            {extractedEvidence.detected_sports.map((sp, sIdx) => (
                              <button
                                key={sIdx}
                                type="button"
                                onClick={() => {
                                  const sportsIdx = pillars.findIndex(p => p.title.toLowerCase().includes("sports") || p.title.toLowerCase().includes("odds"));
                                  const target = sportsIdx !== -1 ? sportsIdx : 1;
                                  addPillarNode(target, `${sp} Live Match Odds & Sessions`, true, false);
                                  toast.success(`Added "${sp}" to ${pillars[target]?.title || "Pillar 2"}`);
                                }}
                                className="text-[11px] px-2 py-0.5 rounded-md bg-amber-950/70 hover:bg-amber-900 text-amber-300 border border-amber-800/60 transition-all cursor-pointer flex items-center gap-1 group"
                                title="Click to add this sport to Sportsbook pillar"
                              >
                                <span>{sp}</span>
                                <Plus className="w-2.5 h-2.5 text-amber-400 opacity-60 group-hover:opacity-100" />
                              </button>
                            ))}
                          </div>
                        ) : (
                          <p className="text-[11px] text-slate-400 italic">
                            No sportsbook markets detected (Casino / Lottery exclusive).
                          </p>
                        )}
                      </div>

                      {/* Card 3: Mobile APK Distribution */}
                      <div className="p-3 bg-slate-800/80 rounded-xl border border-slate-700/80 space-y-2">
                        <div className="flex items-center justify-between text-xs font-semibold text-slate-200">
                          <span className="flex items-center gap-1.5 text-cyan-400">
                            <Smartphone className="w-3.5 h-3.5" />
                            Mobile App & APK Delivery
                          </span>
                          <span className="text-[10px] text-slate-400">
                            {extractedEvidence.apks?.length || 0} Harvested
                          </span>
                        </div>
                        {extractedEvidence.apks && extractedEvidence.apks.length > 0 ? (
                          <div className="space-y-1">
                            {extractedEvidence.apks.map((apk, aIdx) => (
                              <div key={aIdx} className="text-[11px] px-2 py-1 rounded bg-cyan-950/70 text-cyan-200 border border-cyan-800/60 flex items-center justify-between">
                                <span className="font-mono truncate max-w-[200px]">{apk.file_name || apk.package_name || "android_app.apk"}</span>
                                <span className="text-[10px] text-cyan-400 font-bold">{apk.size_mb ? `${apk.size_mb} MB` : "Detected"}</span>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <div className="flex items-center gap-1.5 text-[11px] text-emerald-400 font-medium bg-emerald-950/50 px-2 py-1 rounded border border-emerald-900/60">
                            <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                            <span>0 APKs found on landing page (Web Browser Platform)</span>
                          </div>
                        )}
                      </div>

                      {/* Card 4: Corporate Operator & Licensing */}
                      <div className="p-3 bg-slate-800/80 rounded-xl border border-slate-700/80 space-y-2">
                        <div className="flex items-center justify-between text-xs font-semibold text-slate-200">
                          <span className="flex items-center gap-1.5 text-purple-400">
                            <Building2 className="w-3.5 h-3.5" />
                            Corporate Entity & Licensing
                          </span>
                          <span className="text-[10px] text-slate-400">
                            {extractedEvidence.legal_intelligence?.jurisdiction || "Legal DOM"}
                          </span>
                        </div>
                        {extractedEvidence.legal_intelligence?.company_name ? (
                          <div className="text-[11px] space-y-1 text-slate-200">
                            <div><strong>Entity:</strong> <span className="text-purple-300 font-semibold">{extractedEvidence.legal_intelligence.company_name}</span></div>
                            {extractedEvidence.legal_intelligence.license_number && (
                              <div><strong>License:</strong> <span className="font-mono text-purple-300">{extractedEvidence.legal_intelligence.license_number}</span></div>
                            )}
                            {extractedEvidence.legal_intelligence.registration_number && (
                              <div className="text-[10px] text-slate-400">Reg #: {extractedEvidence.legal_intelligence.registration_number} ({extractedEvidence.legal_intelligence.jurisdiction || "Offshore"})</div>
                            )}
                          </div>
                        ) : (
                          <p className="text-[11px] text-slate-400 italic">
                            No corporate licensing disclaimer harvested in footer.
                          </p>
                        )}
                      </div>
                    </div>

                    {/* Recorded Browser Traversal Steps */}
                    {extractedEvidence.recorded_journey && extractedEvidence.recorded_journey.length > 0 && (
                      <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800 space-y-2">
                        <div className="flex items-center justify-between text-xs font-semibold text-slate-300">
                          <span className="flex items-center gap-1.5 text-blue-400">
                            <Compass className="w-3.5 h-3.5" />
                            Recorded Crawler Navigation Journey ({extractedEvidence.recorded_journey.length} Stages)
                          </span>
                          <span className="text-[10px] text-slate-500 font-mono">Real Browser Telemetry</span>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                          {extractedEvidence.recorded_journey.map((step, sIdx) => (
                            <div key={sIdx} className="flex items-center gap-1.5">
                              <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200 border border-slate-700 font-medium">
                                {sIdx + 1}. {step.stage.replace(/_/g, " ")}
                              </span>
                              {sIdx < (extractedEvidence.recorded_journey?.length || 0) - 1 && (
                                <ArrowRight className="w-2.5 h-2.5 text-slate-500" />
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Quick Component Preset Chips */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-amber-500" />
                  1-Click Quick Add Common Components
                </span>
                <span className="text-[11px] text-slate-400">
                  Targeting: <strong className="text-emerald-600">{pillars[activePillarIdx]?.title || "Active Pillar"}</strong>
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {QUICK_PRESETS.map((preset, pIdx) => (
                  <button
                    key={pIdx}
                    type="button"
                    onClick={() => handleQuickPresetClick(preset)}
                    className="text-[11px] px-2.5 py-1 rounded-lg font-medium bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/60 hover:text-emerald-700 dark:hover:text-emerald-300 border border-slate-200 dark:border-slate-700 transition-all cursor-pointer flex items-center gap-1"
                  >
                    <span>{preset.label}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* 1-Click Investigation Presets for Manual / Un-crawled Targets */}
            <div className="bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900 dark:from-slate-950 dark:via-slate-900 dark:to-slate-950 text-white border border-slate-700/80 rounded-2xl p-4 sm:p-5 shadow-md space-y-3.5">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div>
                  <h3 className="text-sm font-bold text-white flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-amber-400" />
                    ⚡ 1-Click Investigation Presets (Manual / Un-crawled Targets)
                  </h3>
                  <p className="text-[11px] text-slate-300">
                    Instantly load verified archetypes, sequential journey nodes & synchronized Section 5.4 narrative for common enforcement platforms
                  </p>
                </div>
                <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                  Section 5.4 Compliant
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {FULL_PRESET_TEMPLATES.map((tmpl) => (
                  <button
                    key={tmpl.id}
                    type="button"
                    onClick={() => handleApplyPresetTemplate(tmpl)}
                    className="text-left p-3 rounded-xl border border-slate-700/70 hover:border-emerald-400 bg-slate-800/60 hover:bg-slate-800 transition-all cursor-pointer group flex flex-col justify-between space-y-2"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="text-xs font-bold text-white group-hover:text-emerald-400 transition-colors flex items-center gap-1.5">
                          {tmpl.title}
                        </span>
                        <span className="text-[10px] px-1.5 py-0.5 rounded font-medium bg-slate-700 text-slate-300 shrink-0">
                          {tmpl.badge}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-400 line-clamp-2 leading-snug">
                        {tmpl.description}
                      </p>
                    </div>
                    <div className="pt-1.5 border-t border-slate-700/50 flex items-center justify-between text-[10px] text-emerald-400 font-semibold">
                      <span>Apply 3 Pillars & Narrative</span>
                      <ArrowRight className="w-3 h-3 group-hover:translate-x-0.5 transition-transform" />
                    </div>
                  </button>
                ))}
              </div>
            </div>

            {/* Archetype Selector & Label Studio */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-2">
                  <Layers className="w-4 h-4 text-emerald-500" />
                  Platform Architecture Model & Archetype
                </h3>
                <span className="text-[11px] text-slate-400">Section 5.4 Model Selection</span>
              </div>

              {/* 1-Click Archetype Switcher */}
              <div className="p-3.5 bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-700/80 rounded-xl space-y-2.5">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
                  <span className="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5 shrink-0">
                    <SlidersHorizontal className="w-3.5 h-3.5 text-emerald-600" />
                    Target Architecture Model:
                  </span>
                  <div className="flex items-center gap-2 flex-1 sm:justify-end">
                    <select
                      value={selectedArchetype}
                      onChange={(e) => handleArchetypeSelect(e.target.value)}
                      disabled={isSwitchingArchetype || loading}
                      className="text-xs font-semibold px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 border border-slate-300 dark:border-slate-700 focus:outline-emerald-500 cursor-pointer shadow-xs max-w-full sm:max-w-xs"
                    >
                      {ARCHETYPE_OPTIONS.map((opt) => (
                        <option key={opt.id} value={opt.id}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => handleArchetypeSelect("AUTO")}
                      disabled={isSwitchingArchetype || loading}
                      className="text-[11px] h-8 px-2.5 gap-1.5 text-emerald-700 dark:text-emerald-300 border-emerald-300 dark:border-emerald-800 hover:bg-emerald-50 dark:hover:bg-emerald-950/50 cursor-pointer shrink-0"
                      title="Re-run auto-detection from crawl DOM categories, recorded journey & OCR telemetry"
                    >
                      <RefreshCw className={`w-3 h-3 ${isSwitchingArchetype ? "animate-spin" : ""}`} />
                      <span>Re-Detect</span>
                    </Button>
                  </div>
                </div>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
                  {ARCHETYPE_OPTIONS.find((o) => o.id === selectedArchetype)?.description ||
                    "Select an architecture model to instantly reconfigure the diagram root journey, pillars, and Section 5.4 legal narrative to accurately reflect the target."}
                </p>
              </div>

              {/* Custom Header Label Input */}
              <div className="space-y-1.5">
                <label className="text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                  Diagram Banner Title:
                </label>
                <Input
                  value={archetypeLabel}
                  onChange={(e) => setArchetypeLabel(e.target.value)}
                  placeholder="e.g. Online Casino & Sports Wagering Portal, Satta Matka Engine, Betting Exchange"
                  className="text-xs h-9 font-semibold text-slate-800 dark:text-slate-100"
                />
              </div>
            </div>

            {/* Top Sequential Root Steps */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full bg-emerald-500" />
                    Stage 1: Initial Entry & Authentication Flow
                  </h3>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Sequential root nodes leading to the main game lobby and vertical branching point
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={addRootNode}
                  className="text-xs h-8 gap-1.5 border-emerald-300 text-emerald-700 dark:border-emerald-800 dark:text-emerald-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/50 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add Step</span>
                </Button>
              </div>

              <div className="space-y-2.5">
                {rootNodes.map((node, idx) => (
                  <div
                    key={idx}
                    className="p-3 bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-700/80 rounded-xl flex items-start gap-3 transition-all"
                  >
                    <div className="flex flex-col items-center justify-center gap-1 pt-1">
                      <span className="text-[11px] font-mono font-bold px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-300 min-w-6 text-center">
                        #{idx + 1}
                      </span>
                      <div className="flex flex-col gap-0.5">
                        <button
                          type="button"
                          onClick={() => moveRootNode(idx, "up")}
                          disabled={idx === 0}
                          className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 disabled:opacity-30 cursor-pointer"
                          title="Move up"
                        >
                          <MoveUp className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => moveRootNode(idx, "down")}
                          disabled={idx === rootNodes.length - 1}
                          className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 disabled:opacity-30 cursor-pointer"
                          title="Move down"
                        >
                          <MoveDown className="w-3 h-3" />
                        </button>
                      </div>
                    </div>

                    <div className="flex-1 space-y-2">
                      <textarea
                        value={node.text}
                        onChange={(e) => updateRootNode(idx, "text", e.target.value)}
                        rows={2}
                        className="w-full text-xs font-medium p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 focus:outline-emerald-500"
                        placeholder="Node text (use newline for line break)"
                      />
                      <div className="flex items-center gap-4 text-[11px] text-slate-500">
                        <label className="flex items-center gap-1.5 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={!!node.bold}
                            onChange={(e) => updateRootNode(idx, "bold", e.target.checked)}
                            className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                          />
                          <span>Bold Highlight</span>
                        </label>
                        <label className="flex items-center gap-1.5 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={!!node.terminal}
                            onChange={(e) => updateRootNode(idx, "terminal", e.target.checked)}
                            className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                          />
                          <span>Key Milestone / Lobby Launch</span>
                        </label>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => removeRootNode(idx)}
                      className="p-1 text-slate-400 hover:text-rose-500 rounded-lg cursor-pointer transition-all"
                      title="Delete step"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                ))}
              </div>
            </div>

            {/* Functional Pillars / Operational Verticals */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full bg-blue-500" />
                    Stage 2: Wagering Verticals & Operational Pillars
                  </h3>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Parallel vertical pillars (Casino, Sportsbook, Cashier Rails) rendered below the main lobby
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={addPillar}
                  className="text-xs h-8 gap-1.5 border-blue-300 text-blue-700 dark:border-blue-800 dark:text-blue-300 hover:bg-blue-50 dark:hover:bg-blue-950/50 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add Pillar</span>
                </Button>
              </div>

              {/* Pillars List */}
              <div className="space-y-4">
                {pillars.length === 0 ? (
                  <div className="p-6 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-dashed border-slate-300 dark:border-slate-700 text-center space-y-3">
                    <div className="w-10 h-10 rounded-full bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 mx-auto flex items-center justify-center">
                      <AlertTriangle className="w-5 h-5" />
                    </div>
                    <div className="space-y-1">
                      <h4 className="text-sm font-bold text-slate-800 dark:text-slate-200">
                        No Wagering Verticals Extracted (Fallback Eliminated)
                      </h4>
                      <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                        The crawler found no verified casino games or sports odds. To prevent generating an identical, inaccurate diagram for every site, the fake fallback chart has been eliminated.
                      </p>
                    </div>
                    <div className="flex items-center justify-center gap-2 pt-1 flex-wrap">
                      <Button
                        size="sm"
                        onClick={addPillar}
                        className="text-xs font-semibold gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white cursor-pointer"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        <span>Add Custom Pillar</span>
                      </Button>
                      {extractedEvidence && (extractedEvidence.sample_game_titles?.length || 0) > 0 && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={handleApplyExtractedEvidence}
                          className="text-xs font-semibold gap-1.5 border-emerald-400 text-emerald-600 hover:bg-emerald-50 dark:hover:bg-emerald-950/50 cursor-pointer"
                        >
                          <Sparkles className="w-3.5 h-3.5" />
                          <span>Populate from Evidence</span>
                        </Button>
                      )}
                    </div>
                    <div className="pt-2 border-t border-slate-200 dark:border-slate-700/60 max-w-lg mx-auto">
                      <span className="text-[11px] text-slate-400 font-medium block mb-1.5">
                        Or 1-click apply a standard enforcement preset:
                      </span>
                      <div className="flex flex-wrap items-center justify-center gap-1.5">
                        {FULL_PRESET_TEMPLATES.slice(0, 4).map((tmpl) => (
                          <button
                            key={tmpl.id}
                            type="button"
                            onClick={() => handleApplyPresetTemplate(tmpl)}
                            className="text-[11px] px-2.5 py-1 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:border-emerald-500 hover:text-emerald-600 cursor-pointer font-medium transition-all"
                          >
                            ⚡ {tmpl.title}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                ) : (
                  pillars.map((pillar, pIdx) => {
                    const isExpanded = !!expandedPillars[pIdx];
                    const isActive = activePillarIdx === pIdx;
                    const borderClass = isActive
                      ? "border-emerald-400 dark:border-emerald-600 ring-2 ring-emerald-500/10"
                      : "border-slate-200 dark:border-slate-800";

                    return (
                      <div
                        key={pillar.id || pIdx}
                        onClick={() => setActivePillarIdx(pIdx)}
                        className={`bg-slate-50/70 dark:bg-slate-800/40 border ${borderClass} rounded-2xl p-4 transition-all`}
                      >
                        <div className="flex items-center justify-between gap-3">
                          <div className="flex items-center gap-2 flex-1">
                            <span className="p-1.5 rounded-lg bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300 font-mono text-xs font-bold">
                              P{pIdx + 1}
                            </span>
                            <Input
                              value={pillar.title}
                              onChange={(e) => updatePillarTitle(pIdx, e.target.value)}
                              className="text-xs font-bold h-8 flex-1 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700"
                              placeholder="Pillar Title (e.g. Pillar 1: Casino & Instant Games)"
                            />
                            <span className="text-[11px] text-slate-400 shrink-0">
                              ({pillar.nodes?.length || 0} steps)
                            </span>
                          </div>

                          <div className="flex items-center gap-1.5 shrink-0">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setExpandedPillars((prev) => ({ ...prev, [pIdx]: !prev[pIdx] }));
                              }}
                              className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-700 cursor-pointer"
                              title={isExpanded ? "Collapse" : "Expand"}
                            >
                              {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                            </button>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                removePillar(pIdx);
                              }}
                              className="p-1.5 rounded-lg text-slate-400 hover:text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/40 cursor-pointer"
                              title="Remove Pillar"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </div>

                        {/* Expanded Node Steps */}
                        {isExpanded && (
                          <div className="mt-3.5 space-y-2 border-t border-slate-200/80 dark:border-slate-700/80 pt-3">
                            {pillar.nodes.map((node, nIdx) => (
                              <div
                                key={nIdx}
                                className="p-2.5 bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-700/90 rounded-xl flex items-start gap-2.5 shadow-2xs"
                              >
                                <div className="flex flex-col items-center justify-center gap-0.5 pt-0.5">
                                  <span className="text-[10px] font-mono text-slate-400">
                                    #{nIdx + 1}
                                  </span>
                                  <div className="flex flex-col gap-0.5">
                                    <button
                                      type="button"
                                      onClick={() => movePillarNode(pIdx, nIdx, "up")}
                                      disabled={nIdx === 0}
                                      className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 disabled:opacity-30 cursor-pointer"
                                    >
                                      <MoveUp className="w-2.5 h-2.5" />
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => movePillarNode(pIdx, nIdx, "down")}
                                      disabled={nIdx === pillar.nodes.length - 1}
                                      className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 disabled:opacity-30 cursor-pointer"
                                    >
                                      <MoveDown className="w-2.5 h-2.5" />
                                    </button>
                                  </div>
                                </div>

                                <div className="flex-1 space-y-1.5">
                                  <textarea
                                    value={node.text}
                                    onChange={(e) => updatePillarNode(pIdx, nIdx, "text", e.target.value)}
                                    rows={node.text.includes("\n") ? 2 : 1}
                                    className="w-full text-xs font-medium p-1.5 rounded-lg bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 focus:outline-emerald-500"
                                    placeholder="Component step text"
                                  />
                                  <div className="flex items-center gap-3 text-[10px] text-slate-500">
                                    <label className="flex items-center gap-1 cursor-pointer">
                                      <input
                                        type="checkbox"
                                        checked={!!node.bold}
                                        onChange={(e) => updatePillarNode(pIdx, nIdx, "bold", e.target.checked)}
                                        className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                                      />
                                      <span>Bold Title</span>
                                    </label>
                                    <label className="flex items-center gap-1 cursor-pointer">
                                      <input
                                        type="checkbox"
                                        checked={!!node.terminal}
                                        onChange={(e) => updatePillarNode(pIdx, nIdx, "terminal", e.target.checked)}
                                        className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                                      />
                                      <span>Outcome / Terminal Node</span>
                                    </label>
                                  </div>
                                </div>

                                <button
                                  type="button"
                                  onClick={() => removePillarNode(pIdx, nIdx)}
                                  className="p-1 text-slate-400 hover:text-rose-500 cursor-pointer"
                                  title="Delete node"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            ))}

                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => addPillarNode(pIdx)}
                              className="w-full text-xs h-7 gap-1 border border-dashed border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                            >
                              <Plus className="w-3 h-3" />
                              <span>Add Node to {pillar.title}</span>
                            </Button>
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            </div>

            {/* Section 5.4 Report Narrative Customizer */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3 flex-wrap gap-2">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                    <FileText className="w-4 h-4 text-purple-500" />
                    Section 5.4 Report Narrative (Court Document Synced)
                  </h3>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Mandatory 4-pillar narrative attached in official Word & PDF reports directly above the workflow flowchart
                  </p>
                </div>
                <div className="flex items-center gap-2 flex-wrap">
                  {autoSyncNarrative && !narrativeIsManual ? (
                    <span className="flex items-center gap-1 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800/80 px-2.5 py-1 rounded-lg">
                      <CheckCircle className="w-3 h-3 text-emerald-500" />
                      Auto-Synced with Flowchart
                    </span>
                  ) : (
                    <span className="flex items-center gap-1 text-[11px] font-semibold text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-800/80 px-2.5 py-1 rounded-lg">
                      <Wrench className="w-3 h-3 text-amber-500" />
                      Custom Edited by Analyst
                    </span>
                  )}
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={handleRecomputeNarrative}
                    className="text-xs h-8 gap-1.5 cursor-pointer text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-800 hover:bg-purple-50 dark:hover:bg-purple-950/50"
                    title="Recalculate legal narrative strictly based on the current flowchart pillars and entry steps"
                  >
                    <Wand2 className="w-3.5 h-3.5 text-purple-500" />
                    <span>Re-sync from Flowchart</span>
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={handleCopyNarrative}
                    className="text-xs h-8 gap-1.5 cursor-pointer"
                  >
                    {copiedNarrative ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                    <span>{copiedNarrative ? "Copied" : "Copy"}</span>
                  </Button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3">
                {section54Bullets.map((bullet, bIdx) => (
                  <div
                    key={bIdx}
                    className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-700/80 space-y-1.5"
                  >
                    <div className="flex items-center gap-2">
                      <span className="w-1.5 h-1.5 rounded-full bg-purple-500 shrink-0" />
                      <Input
                        value={bullet.title}
                        onChange={(e) => updateNarrativeBullet(bIdx, "title", e.target.value)}
                        className="text-xs font-bold h-7 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700"
                        placeholder="Bullet Title"
                      />
                    </div>
                    <textarea
                      value={bullet.description}
                      onChange={(e) => updateNarrativeBullet(bIdx, "description", e.target.value)}
                      rows={2}
                      className="w-full text-xs font-normal p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 focus:outline-purple-500 leading-relaxed"
                      placeholder="Official narrative description..."
                    />
                  </div>
                ))}
              </div>
            </div>

            {/* Primary Action Button (Bottom Sticky Bar) */}
            <div className="sticky bottom-4 z-20 bg-slate-900/95 dark:bg-slate-950/95 backdrop-blur-md p-3.5 rounded-2xl border border-slate-800 shadow-xl flex items-center justify-between gap-4 flex-wrap">
              <div className="flex items-center gap-2.5 text-xs text-slate-300">
                {isApproved ? (
                  <span className="flex items-center gap-1.5 text-emerald-400 font-bold bg-emerald-950/80 border border-emerald-800/80 px-2.5 py-1 rounded-lg">
                    <CheckCircle className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                    Verified & Approved for Section 5.4 {approvedBy ? `by ${approvedBy}` : ""}
                  </span>
                ) : (
                  <span className="flex items-center gap-1.5 text-amber-300 font-semibold bg-amber-950/70 border border-amber-800/60 px-2.5 py-1 rounded-lg">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                    Pending Analyst Verification (Draft)
                  </span>
                )}
                <span className="hidden sm:inline text-slate-400 text-[11px]">
                  {isApproved
                    ? "Locked into Section 5.4 of final court dossier."
                    : "Review extracted framework facts above before approving."}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => handleSaveCustomSpec(false)}
                  disabled={isSaving || loading}
                  className="bg-slate-800 hover:bg-slate-700 text-slate-200 border-slate-700 font-semibold text-xs gap-1.5 px-3 py-2 rounded-xl cursor-pointer"
                  title="Save current diagram structure as a draft"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>Save Draft</span>
                </Button>
                <Button
                  variant="default"
                  size="default"
                  onClick={() => handleSaveCustomSpec(true)}
                  disabled={isSaving || loading}
                  className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs gap-2 px-5 py-2.5 rounded-xl shadow-lg cursor-pointer"
                >
                  {isSaving ? (
                    <>
                      <RefreshCw className="w-4 h-4 animate-spin" />
                      <span>Compiling 300 DPI Canvas...</span>
                    </>
                  ) : (
                    <>
                      <CheckCircle className="w-4 h-4" />
                      <span>Approve & Compile Court Flowchart</span>
                    </>
                  )}
                </Button>
              </div>
            </div>
          </div>

          {/* RIGHT COLUMN: STICKY LIVE CANVAS PREVIEW (5 COLS) */}
          <div className="lg:col-span-5 space-y-4 lg:sticky lg:top-4 self-start">
            <div className="bg-slate-900 rounded-2xl border border-slate-800 shadow-md overflow-hidden">
              <div className="bg-slate-900/90 backdrop-blur-md border-b border-slate-800 px-4 py-2.5 flex items-center justify-between text-slate-200">
                <div className="flex items-center gap-2 text-xs font-semibold">
                  <span className="w-2 h-2 rounded-full bg-emerald-400" />
                  <span>Live Architecture Preview</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={handleZoomOut}
                    className="p-1 hover:bg-slate-800 rounded text-slate-400 hover:text-white transition-all cursor-pointer"
                    title="Zoom Out"
                  >
                    <ZoomOut className="w-3.5 h-3.5" />
                  </button>
                  <span className="text-[11px] font-mono font-medium px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                    {zoom}%
                  </span>
                  <button
                    onClick={handleZoomIn}
                    className="p-1 hover:bg-slate-800 rounded text-slate-400 hover:text-white transition-all cursor-pointer"
                    title="Zoom In"
                  >
                    <ZoomIn className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={handleResetZoom}
                    className="p-1 hover:bg-slate-800 rounded text-slate-400 hover:text-white transition-all cursor-pointer"
                    title="Reset Zoom"
                  >
                    <RotateCcw className="w-3 h-3" />
                  </button>
                </div>
              </div>

              <div className="p-4 bg-slate-950/70 overflow-auto flex items-center justify-center min-h-[480px]">
                {loading || isSaving ? (
                  <div className="flex flex-col items-center justify-center gap-2.5 py-20 text-slate-400">
                    <RefreshCw className="w-7 h-7 animate-spin text-emerald-500" />
                    <p className="text-xs font-medium">
                      {isSaving ? "Compiling 300-DPI high-res diagram..." : "Loading architecture..."}
                    </p>
                  </div>
                ) : data?.diagram_url ? (
                  <div
                    className="transition-all duration-150 ease-out flex justify-center"
                    style={{ width: `${zoom}%`, maxWidth: "none" }}
                  >
                    <img
                      src={`${data.diagram_url}?_cb=${cacheKey}`}
                      alt={`Workflow diagram for ${data.domain}`}
                      className="rounded-lg shadow-xl border border-slate-200/20 max-w-full h-auto bg-white"
                    />
                  </div>
                ) : (
                  <div className="text-center py-16 text-slate-400 space-y-2">
                    <Info className="w-7 h-7 mx-auto text-slate-500" />
                    <p className="text-xs">Diagram not compiled yet.</p>
                  </div>
                )}
              </div>

              {/* Status footer */}
              <div className="px-4 py-2.5 bg-slate-950 border-t border-slate-800/80 flex items-center justify-between text-[11px] text-slate-400">
                <span className="flex items-center gap-1.5 text-emerald-400 font-medium">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Court Report Sync Active
                </span>
                <span>{data?.file_size_kb || 0} KB • 300 DPI</span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* VIEW MODE 2: EXPANSIVE FULL CANVAS PREVIEW */}
      {viewMode === "canvas" && (
        <div
          ref={containerRef}
          className="bg-slate-900 rounded-2xl border border-slate-800 shadow-md overflow-hidden relative"
        >
          {/* Floating Toolbar */}
          <div className="sticky top-0 z-10 bg-slate-900/90 backdrop-blur-md border-b border-slate-800/80 px-4 py-2.5 flex items-center justify-between gap-3 text-slate-200">
            <div className="flex items-center gap-2 text-xs font-medium">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              <span className="font-bold text-white tracking-wide">
                {data?.domain || "Target Platform"}
              </span>
              <span className="text-slate-500">•</span>
              <span className="text-slate-400">
                {data?.resolution || "300 DPI High-Resolution"}
              </span>
              {data?.file_size_kb ? (
                <>
                  <span className="text-slate-500">•</span>
                  <span className="text-slate-400">{data.file_size_kb} KB</span>
                </>
              ) : null}
            </div>

            <div className="flex items-center gap-1.5">
              <button
                onClick={handleZoomOut}
                className="p-1.5 hover:bg-slate-800 rounded-lg text-slate-400 hover:text-white transition-all cursor-pointer"
                title="Zoom Out"
              >
                <ZoomOut className="w-4 h-4" />
              </button>
              <span className="text-xs font-mono font-medium px-2 py-0.5 rounded bg-slate-800/80 text-slate-300 min-w-12 text-center">
                {zoom}%
              </span>
              <button
                onClick={handleZoomIn}
                className="p-1.5 hover:bg-slate-800 rounded-lg text-slate-400 hover:text-white transition-all cursor-pointer"
                title="Zoom In"
              >
                <ZoomIn className="w-4 h-4" />
              </button>
              <button
                onClick={handleResetZoom}
                className="p-1.5 hover:bg-slate-800 rounded-lg text-slate-400 hover:text-white transition-all cursor-pointer"
                title="Reset Zoom"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
              <div className="h-4 w-px bg-slate-800 mx-1" />
              <button
                onClick={toggleFullscreen}
                className="p-1.5 hover:bg-slate-800 rounded-lg text-slate-400 hover:text-white transition-all cursor-pointer"
                title={isFullscreen ? "Exit Fullscreen" : "Fullscreen Preview"}
              >
                {isFullscreen ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {/* Canvas Display */}
          <div className="p-6 overflow-auto flex items-center justify-center min-h-[650px] bg-slate-950/60">
            {loading ? (
              <div className="flex flex-col items-center justify-center gap-3 py-20 text-slate-400">
                <RefreshCw className="w-7 h-7 animate-spin text-emerald-500" />
                <p className="text-xs font-medium">Generating Section 5.4 architecture flowchart...</p>
              </div>
            ) : data?.diagram_url ? (
              <div
                className="transition-all duration-150 ease-out flex justify-center"
                style={{ width: `${zoom}%`, maxWidth: "none" }}
              >
                <img
                  src={`${data.diagram_url}?_cb=${cacheKey}`}
                  alt={`Technical Architecture and User Journey Workflow Diagram for ${data.domain}`}
                  className="rounded-xl shadow-2xl border border-slate-200/20 max-w-full h-auto bg-white"
                />
              </div>
            ) : (
              <div className="text-center py-20 text-slate-400 space-y-2">
                <Info className="w-8 h-8 mx-auto text-slate-500" />
                <p className="text-xs">Diagram not available for this task.</p>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => fetchDiagramData(true)}
                  className="text-xs font-semibold cursor-pointer"
                >
                  Generate Diagram Now
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
