// Show data as the file format has it. The server validates; the editor
// keeps the data loose so a half-typed value never gets lost.

export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };

export interface Cue {
  type: string;
  id: string;
  number?: string;
  name?: string;
  target?: string;
  cues?: Cue[];
  [key: string]: unknown;
}

export interface CueList {
  id: string;
  name?: string;
  cues: Cue[];
  [key: string]: unknown;
}

export interface Show {
  cute: 1;
  title?: string;
  cue_lists: CueList[];
  [key: string]: unknown;
}

export interface ApiIssue {
  message: string;
  path: (string | number)[];
  cue_id: string | null;
  field: string | null;
  /** The server's name for the cue ('cue 12 "Rain"'), if it's about one. */
  cue?: string | null;
}

export interface CheckResult {
  ok: boolean;
  show: Show | null;
  errors: ApiIssue[];
  warnings: ApiIssue[];
  data?: { [key: string]: Json } | null;
}

export interface ExportResult {
  script: string;
  filename: string;
  setup_sheet: string[];
  /** What couldn't be carried over; the message leaves out the cue, which is in cue_id / cue. */
  warnings: ApiIssue[];
}

export interface QlcExportResult {
  filename: string;
  /** A zip of the workspace and its fixture definitions, base64-encoded. */
  archive: string;
  files: string[];
  setup_sheet: string[];
  warnings: ApiIssue[];
}

export interface GoogleConfig {
  client_id: string;
  api_key: string;
  app_id: string;
}

export type JsonSchema = { [key: string]: any };
