// Apply the stored theme before first paint so no light/dark flash is possible.
      (function () {
        var mode = 'dark';
        try {
          var stored = window.localStorage.getItem('tradely.theme');
          if (stored === 'light' || stored === 'dark') mode = stored;
        } catch (error) { /* storage blocked: dark default */ }
        var root = document.documentElement;
        root.dataset.theme = mode;
        root.style.colorScheme = mode;
        var meta = document.querySelector('meta[name="theme-color"]');
        if (meta) meta.content = mode === 'light' ? '#FFFFFF' : '#000000';
      })();
