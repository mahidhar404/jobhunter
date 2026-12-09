/**
 * Legacy stub — OmniDex beta toggles, body classes, and persistence live in app.js
 * (initOmnidexBetaToggles). Pi/Mac trees that still script-tag this file must not
 * double-bind #beta-master-toggle or fight localStorage / body classes.
 */
(function () {
  "use strict";

  var unsub = function () {};

  window.OmniDexBeta = {
    isOn: function () {
      return false;
    },
    apply: function () {},
    subscribe: function () {
      return unsub;
    },
    masterOn: function () {
      return false;
    },
    initFromBuild: function () {},
  };
})();