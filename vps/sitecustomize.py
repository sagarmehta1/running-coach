import sys


def _dbg(msg):
    sys.stderr.write("[uc-fix] %s\n" % (msg,))
    sys.stderr.flush()


def _install_uc_display_fix():
    try:
        import platform
        if platform.system() != "Linux":
            return
        import seleniumbase
        from seleniumbase import config as sb_config
        _orig_Driver = seleniumbase.Driver

        def _ensure_managed_display():
            try:
                cur = getattr(sb_config, "_virtual_display", None)
                if cur:
                    _dbg("display already managed: %r" % (cur,))
                    return
                from sbvirtualdisplay import Display
                w = getattr(sb_config, "_xvfb_width", None) or 1366
                h = getattr(sb_config, "_xvfb_height", None) or 768
                disp = Display(visible=True, size=(w, h), backend="xvfb", use_xauth=True)
                disp.start()
                sb_config._virtual_display = disp
                sb_config.headless_active = True
                import os
                _dbg("started managed display; DISPLAY=%s" % os.environ.get("DISPLAY"))
            except Exception as e:
                _dbg("managed display FAILED: %r" % (e,))

        def _cdp_navigate(self, url, reconnect_time=None):
            # Headless-server-safe Cloudflare bypass. Replaces the stock
            # uc_open_with_reconnect() (whose 2nd chromedriver service.start()
            # dies on this box). Instead: CDP-mode navigate -> click the CF
            # Turnstile via GUI on the managed Xvfb -> reconnect webdriver so
            # the tool's normal find_element/click/type code keeps working.
            import time as _t
            self.uc_open_with_cdp_mode(url)
            for _attempt in range(4):
                title = ""
                try:
                    title = self.cdp.get_title() or ""
                except Exception:
                    pass
                low = title.lower()
                if title and "just a moment" not in low and "checking" not in low \
                        and "verify" not in low:
                    break
                try:
                    self.uc_gui_click_captcha()
                except Exception as e:
                    _dbg("captcha click err: %r" % (e,))
                _t.sleep(4)
            try:
                self.connect()
            except Exception as e:
                _dbg("connect() err: %r" % (e,))

        def _patched_Driver(*args, **kwargs):
            _dbg("Driver() intercepted; kwargs=%s" % (sorted(kwargs) or "[]"))
            _ensure_managed_display()
            drv = _orig_Driver(*args, **kwargs)
            try:
                import types
                drv.uc_open_with_reconnect = types.MethodType(_cdp_navigate, drv)
                _dbg("uc_open_with_reconnect -> CDP recipe installed")
            except Exception as e:
                _dbg("CDP recipe install FAILED: %r" % (e,))
            return drv

        _patched_Driver._uc_display_fix = True
        seleniumbase.Driver = _patched_Driver
        _dbg("installed; seleniumbase.Driver patched (display + CDP nav)")
    except Exception as e:
        _dbg("NOT installed: %r" % (e,))


_install_uc_display_fix()
