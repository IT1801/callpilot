import type { components } from "@/lib/api-types";

type Schemas = components["schemas"];

export type CallSummary = Schemas["CallSummary"];
export type CallStatus = Schemas["CallStatus"];
export type Tier = Schemas["Tier"];
export type Speaker = Schemas["Speaker"];
export type DemoCustomer = Schemas["DemoCustomer"];
export type DemoConfig = Schemas["DemoConfig"];
export type CurrentUser = Schemas["UserOut"];
export type EscalationReason = Schemas["EscalationReason"];
export type EscalationStatus = Schemas["EscalationStatus"];
export type CardBlockIntent = Schemas["CardBlockReason"];
export type CardBlockSummary = Schemas["CardBlockOut"];
export type HandoverSummary = Schemas["HandoverSummaryOut"];
export type OutboundHandover = Schemas["OutboundHandoverOut"];
export type EscalationCard = Schemas["EscalationCard"];
export type EscalationDetail = Schemas["EscalationDetail"];
export type HandoverTurn = Schemas["HandoverTurnOut"];
export type VerificationTimelineEntry = Schemas["VerificationTimelineEntryOut"];
export type TakeoverRefusal = Schemas["TakeoverRefusal"];
export type TakeoverRefusalCode = Schemas["TakeoverRefusalCode"];
export type EscalationOutcome = Schemas["EscalationOut"];
export type TakeoverStarted = Schemas["TakeoverStartedOut"];

export type CardType = Schemas["CardType"];
export type BlockedCard = { type: CardType; lastFour: string };
export type CardBlockedAction = { kind: "card_blocked"; reference: string; cards: BlockedCard[] };
export type TurnAction = CardBlockedAction;
export type CardBlockReason = Schemas["CardBlockReason"];
export type CardBlockRow = Schemas["CardBlockRow"];
export type FailedVerificationStep = Schemas["FailedStep"];
export type FailedAttemptRow = Schemas["FailedAttemptRow"];
export type OutboxMessage = Schemas["OutboxMessageOut"];

// The API types a stored turn's action as an open object; the only kind the backend writes is card_blocked.
export type Turn = Omit<Schemas["TurnOut"], "action"> & { action?: TurnAction | null };
export type CallDetail = Omit<Schemas["CallDetail"], "turns"> & { turns: Turn[] };
export type CallDirection = Schemas["CallDirection"];

export type CampaignSummary = Schemas["CampaignOut"];
export type CampaignStatus = Schemas["CampaignStatus"];
export type CampaignDetail = Omit<Schemas["CampaignDetailOut"], "borrowers"> & { borrowers: BorrowerRow[] };
export type PromiseSummary = Schemas["PromiseOut"];
export type BorrowerRow = Schemas["BorrowerRowOut"];
export type CampaignClock = Schemas["ClockOut"];
export type CampaignOutcomeCounts = Schemas["OutcomeCountsOut"];
export type UploadPreview = Schemas["UploadPreviewOut"];
export type UploadError = Schemas["UploadErrorOut"];
export type CampaignRefusal = Schemas["CampaignRefusalOut"];
export type RunRefusal = Schemas["RunRefusal"];
export type StopRefusal = RunRefusal;
