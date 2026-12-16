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
