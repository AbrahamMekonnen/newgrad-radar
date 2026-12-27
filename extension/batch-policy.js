(function(root,factory){const api=factory();if(typeof module!=='undefined'&&module.exports)module.exports=api;root.HireRadarBatchPolicy=api;})(typeof globalThis!=='undefined'?globalThis:this,function(){
  const capacity = (state = {}, maximum = 7) => {
    // Watch mode (the default): one visible application at a time.
    return state.watch === false ? maximum : 1;
  };
  const MAX_WAITING = 12;
  const outcome = (state = {}, stage) => stage === 'failed'
    ? { ...state, canaryFailed: false, failedCount: Number(state.failedCount || 0) + 1 }
    : { ...state, canaryCompleted: Number(state.canaryCompleted || 0) + 1 };
  const shouldRollover = (claimed = 0, active = 0, campaignSize = 50) =>
    Number(claimed || 0) >= campaignSize && Number(active || 0) === 0;
  return { MAX_WAITING, capacity, outcome, shouldRollover };
});
