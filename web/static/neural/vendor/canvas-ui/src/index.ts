import { createParticleScroll } from "./ParticleScrollVanilla";
import { createParticleSelect } from "./ParticleSelectVanilla";
import { createDecryptReveal } from "./DecryptRevealVanilla";
import { createVHS } from "./VHSVanilla";
(globalThis as any).CanvasUI = { createParticleScroll, createParticleSelect, createDecryptReveal, createVHS };
