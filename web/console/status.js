/* Same-origin status record only. A failed read leaves the static zeros. */
(function () {
  'use strict';

  function isBool(value) {
    return value === true || value === false;
  }

  function isCount(value) {
    return typeof value === 'number' && Number.isFinite(value) && Math.floor(value) === value;
  }

  function usable(data) {
    var i;
    if (!data || typeof data !== 'object') return false;
    if (!isBool(data.certified) || !isBool(data.live_execution) || !isBool(data.merge_pause)) return false;
    if (!isCount(data.official_counted) || !isCount(data.approved_stake_u)) return false;
    if (!Object.prototype.hasOwnProperty.call(data, 'final_card') || data.final_card !== null) return false;
    if (data.source !== 'web/console/status.json') return false;
    if (!Array.isArray(data.commands) || data.commands.length === 0) return false;
    for (i = 0; i < data.commands.length; i += 1) {
      if (typeof data.commands[i] !== 'string' || data.commands[i].length === 0) return false;
    }
    return true;
  }

  function paint(data) {
    var fields = {
      certified: data.certified,
      live_execution: data.live_execution,
      official_counted: data.official_counted,
      approved_stake_u: data.approved_stake_u
    };
    Object.keys(fields).forEach(function (key) {
      var node = document.querySelector('[data-status-field="' + key + '"]');
      if (node) node.textContent = String(fields[key]);
    });
    var raw = document.getElementById('status-raw');
    if (raw) {
      raw.textContent = [
        'certified: ' + String(data.certified),
        'live_execution: ' + String(data.live_execution),
        'official_counted: ' + String(data.official_counted),
        'approved_stake_u: ' + String(data.approved_stake_u),
        'merge_pause: ' + String(data.merge_pause),
        'final_card: unavailable'
      ].join('\n');
    }
    var list = document.getElementById('command-list');
    if (list) {
      while (list.firstChild) list.removeChild(list.firstChild);
      data.commands.forEach(function (name) {
        var item = document.createElement('li');
        item.textContent = name;
        list.appendChild(item);
      });
    }
    var foot = document.getElementById('status-source');
    if (foot) {
      foot.textContent = 'Loaded from ' + data.source + '. A failed read keeps certified false and the zero counts. This view does not invent a price, a line, or a stake.';
    }
  }

  fetch('./status.json', {cache: 'no-store'})
    .then(function (response) {
      if (!response.ok) throw new Error('status record unavailable');
      return response.json();
    })
    .then(function (data) {
      if (!usable(data)) return;
      paint(data);
    })
    .catch(function () {
      /* Keep the zeros already printed in status.html. */
    });
})();
