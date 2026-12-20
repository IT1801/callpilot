import type { components } from "@/lib/api-types";

type Schemas = components["schemas"];

export type CallSummary = Schemas["CallSummary"];
export type CallDetail = Schemas["CallDetail"];
export type CallStatus = Schemas["CallStatus"];
export type Tier = Schemas["Tier"];
export type Speaker = Schemas["Speaker"];
export type Turn = Schemas["TurnOut"];
export type DemoCustomer = Schemas["DemoCustomer"];
export type DemoConfig = Schemas["DemoConfig"];
export type CurrentUser = Schemas["UserOut"];
export type EscalationCard = Schemas["EscalationCard"];
export type EscalationDetail = Schemas["EscalationDetail"];
export type EscalationReason = Schemas["EscalationReason"];
export type EscalationStatus = Schemas["EscalationStatus"];
export type HandoverSummary = Schemas["HandoverSummaryOut"];
export type HandoverTurn = Schemas["HandoverTurnOut"];
export type VerificationTimelineEntry = Schemas["VerificationTimelineEntryOut"];
export type TakeoverStarted = Schemas["TakeoverStartedOut"];
export type TakeoverRefusal = Schemas["TakeoverRefusal"];
export type TakeoverRefusalCode = Schemas["TakeoverRefusalCode"];
export type EscalationOutcome = Schemas["EscalationOut"];
