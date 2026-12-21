// The design code's components (docs/design/DESIGN_CODE.md «Компоненты»): shadcn/ui on Radix,
// painted with the tokens. Pages build from these and nothing else.
export { Badge, YourTurn, type Tone } from "./badge";
export { Button, buttonVariants, type ButtonProps } from "./button";
export { Card, KeyFigure, Num, Panel } from "./card";
export {
  BeforeAfter,
  FileRow,
  Notice,
  PhotoSlot,
  Progress,
  Table,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "./data";
export { Checkbox, Field, Input, Label, Select, Textarea } from "./field";
export { Dialog, Sheet } from "./overlay";
export {
  AI_NAME,
  Avatar,
  OriginMark,
  Person,
  RuleRow,
  StageBar,
  STEPS,
  STEPS_IN,
  stepsOf,
  type OriginKind,
  type RuleState,
} from "./process";
export { cn, formatBytes, formatDay, formatUsd } from "@/lib/utils";
