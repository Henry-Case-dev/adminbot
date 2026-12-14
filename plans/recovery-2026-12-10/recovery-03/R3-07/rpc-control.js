/**
 * R3-07 staging: plugin RPC surface for the Native GUI pause/resume control.
 *
 * Register from index.js:
 *   const {Control}=await import('./rpc-control.js');
 *   await ctx.rpc.register(Control,{
 *     status:({sessionID})=>guard.pauseStatus(sessionID),
 *     pause:({sessionID,reason})=>guard.pause(sessionID,{reason}),
 *     resume:({sessionID})=>guard.resume(sessionID),
 *   });
 *
 * The RPC is dispatched over the existing authenticated local route
 * POST /api/rpc/workflow.continuation-guard.control/:method
 * with body {"input":{...}}. No Desktop modification is required: the Desktop
 * plugin calls it through ctx.client.rpc(Control).
 */
import { Rpc } from '@opencode/plugin/rpc';

const output = {
  type: 'object',
  properties: {
    text: { type: 'string' },
    paused: { type: 'boolean' },
    pauseID: { type: 'string' },
    pausedAt: { type: 'number' },
    reason: { type: 'string' },
    changed: { type: 'boolean' },
    prompted: { type: 'boolean' },
    stop: { type: 'string' },
    active: { type: 'string' },
  },
  required: ['text', 'paused'],
  additionalProperties: false,
};

export const Control = Rpc.define({
  id: 'workflow.continuation-guard.control',
  methods: {
    status: {
      input: {
        type: 'object',
        properties: { sessionID: { type: 'string' } },
        required: ['sessionID'],
        additionalProperties: false,
      },
      output,
    },
    pause: {
      input: {
        type: 'object',
        properties: {
          sessionID: { type: 'string' },
          reason: { type: 'string' },
        },
        required: ['sessionID'],
        additionalProperties: false,
      },
      output,
    },
    resume: {
      input: {
        type: 'object',
        properties: { sessionID: { type: 'string' } },
        required: ['sessionID'],
        additionalProperties: false,
      },
      output,
    },
  },
  events: { changed: { schema: { type: 'object', additionalProperties: false } } },
});
