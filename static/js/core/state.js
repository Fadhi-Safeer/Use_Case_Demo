'use strict';

const state = {
  activeTab: 'gear',
  activeRunningTab: null,   // 'gear' | 'weapon' | 'custom' | null

  tabs: {
    gear:   { liveSessionId: null, lastSeenSeq: 0 },
    weapon: { liveSessionId: null, lastSeenSeq: 0 },
    custom: { liveSessionId: null, lastSeenSeq: 0 },
  },

  camera: { ok: false },
};
