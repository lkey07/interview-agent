import { useSyncExternalStore } from 'react';
import type { CallState, VoiceCall } from '@/lib/voice/call';

export const useCallState = (call: VoiceCall): CallState =>
  useSyncExternalStore(call.subscribe, call.snapshot, call.snapshot);
