import { mount } from "./mount";
import { cellWidth } from "./width";
import * as spinners from "./pieces/spinners";
import * as skeleton from "./pieces/skeleton";
import * as progress_bar from "./pieces/progress-bar";
import * as digital_clock from "./pieces/digital-clock";
import * as kotlin from "./pieces/kotlin";
import * as wave_text from "./pieces/wave-text";
import * as scramble from "./pieces/scramble";
import * as heartbeat from "./pieces/heartbeat";
import * as gauge from "./pieces/gauge";
import * as radar from "./pieces/radar";
import * as sparkline from "./pieces/sparkline";
import * as not_found from "./pieces/not-found";
import * as uptime_bar from "./pieces/uptime-bar";
const pieces: Record<string, unknown> = {
  "spinners": spinners,
  "skeleton": skeleton,
  "progress-bar": progress_bar,
  "digital-clock": digital_clock,
  "kotlin": kotlin,
  "wave-text": wave_text,
  "scramble": scramble,
  "heartbeat": heartbeat,
  "gauge": gauge,
  "radar": radar,
  "sparkline": sparkline,
  "not-found": not_found,
  "uptime-bar": uptime_bar,
};
(globalThis as any).AsciiRest = { mount, cellWidth, pieces };
