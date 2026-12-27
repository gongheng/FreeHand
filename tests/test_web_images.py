"""Image attachments and fitted previews in Chromium, using only generated local images."""
from __future__ import annotations

import base64
import json

import pytest

from browser_ui import click, key, review_screenshots
from repl_driver import wait_until
import test_web_timeline as timeline

page = timeline.page


def attach_images(page, sizes):
    page.eval("""(async () => {
      const files = [];
      for (const [width, height, name] of SIZES) {
        const canvas = document.createElement('canvas');
        canvas.width = width; canvas.height = height;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#f4f4f5'; ctx.fillRect(0, 0, width, height);
        const gradient = ctx.createLinearGradient(0, 0, width, height);
        gradient.addColorStop(0, '#ff546b'); gradient.addColorStop(.5, '#855afa');
        gradient.addColorStop(1, '#23b8df');
        ctx.fillStyle = gradient;
        ctx.fillRect(width * .08, height * .14, width * .84, height * .52);
        ctx.fillStyle = '#27272a';
        ctx.font = `${Math.max(12, Math.min(width, height) * .06)}px sans-serif`;
        ctx.textAlign = 'center'; ctx.fillText(`${width} × ${height}`, width / 2, height * .85);
        for (const x of [0, width - 12]) for (const y of [0, height - 12]) ctx.fillRect(x, y, 12, 12);
        const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
        files.push(new File([blob], name, {type:'image/png'}));
      }
      attach(files);
    })()""".replace("SIZES", json.dumps(sizes)))
    page.wait_for(f"view.images.length === {len(sizes)} && pendingAttachments().length === 0")
    page.wait_for("[...$('thumbs').querySelectorAll('img')].every(i => i.complete && i.naturalWidth)")


def assert_fitted(page):
    page.wait_for("Boolean(document.querySelector('dialog.picture[open] .picture-stage img')?.naturalWidth)")
    assert page.eval("""(() => {
      const box = document.querySelector('dialog.picture[open]');
      const stage = box.querySelector('.picture-stage');
      const img = stage.querySelector('img');
      const b = box.getBoundingClientRect(), s = stage.getBoundingClientRect(), r = img.getBoundingClientRect();
      const scale = Math.min(1, s.width / img.naturalWidth, s.height / img.naturalHeight);
      return b.left >= 0 && b.top >= 0 && b.right <= innerWidth && b.bottom <= innerHeight
        && r.left >= s.left - 1 && r.top >= s.top - 1 && r.right <= s.right + 1 && r.bottom <= s.bottom + 1
        && Math.abs(r.width - img.naturalWidth * scale) < 1
        && Math.abs(r.height - img.naturalHeight * scale) < 1
        && box.scrollWidth === box.clientWidth && box.scrollHeight === box.clientHeight
        && stage.scrollWidth === stage.clientWidth && stage.scrollHeight === stage.clientHeight;
    })()""")


def test_image_tiles_are_compact_wrap_and_preserve_the_draft(page):
    name = 'Screenshot 2026-11-27 at 04.55.47 — a very long image filename.png'
    page.set_viewport(1440, 900)
    page.eval("setInput('Keep this draft'); grow()")
    attach_images(page, [(1200, 480, name), (400, 900, 'portrait.png'), (240, 240, 'square.png'),
                         (1200, 200, 'panorama.png'), (200, 1200, 'long.png'), (300, 180, 'small.png'),
                         (640, 480, 'photo.png'), (480, 640, 'last.png')])
    page.eval("attach([new File(['Notes'], 'notes.txt', {type:'text/plain'})])")
    page.wait_for("view.files.length === 1")
    for width, height in [(1440, 900), (390, 700), (320, 620)]:
        page.set_viewport(width, height)
        assert page.eval("""(() => {
          const box = $('thumbs').getBoundingClientRect();
          return [...document.querySelectorAll('.image-thumb')].every(tile => {
            const r = tile.getBoundingClientRect();
            return r.width === 76 && r.height === 76 && r.left >= box.left && r.right <= box.right + 1
              && getComputedStyle(tile.querySelector('img')).objectFit === 'contain';
          }) && document.documentElement.scrollWidth <= innerWidth
            && $('composer').getBoundingClientRect().bottom <= innerHeight;
        })()""")
        titles = page.eval("[...document.querySelectorAll('.image-preview')].map(b => b.title)")
        assert any(title.startswith(name + ' · ') for title in titles)
        assert not page.eval("$('thumbs').querySelector('figcaption')")
        review_screenshots(page, f'image-attachments-{width}')
    page.eval("document.querySelector('.image-preview').focus()")
    key(page, 'Enter')
    assert_fitted(page)
    key(page, 'Escape')
    page.wait_for("!dialog.open")
    assert page.eval("document.activeElement.matches('.image-preview')")
    removed = page.eval("view.images[0].name")
    click(page, '.image-remove .i')
    assert page.eval("view.images.length") == 7
    assert removed not in page.eval("view.images.map(i => i.name)")
    assert page.eval("!dialog.open && document.activeElement === input && input.value === 'Keep this draft'")
    assert page.eval("view.files[0].text") == 'Notes'
    for _ in range(7):
        click(page, '.image-remove')
    assert page.eval("!$('thumbs').hidden && !$('thumbs').querySelector('.image-thumb')")
    click(page, '#thumbs .file button')
    assert page.eval("$('thumbs').hidden && input.value === 'Keep this draft'")


@pytest.mark.parametrize('size', [(2400, 800), (600, 2400), (100, 60)])
def test_image_preview_fits_both_axes_and_resizes_without_scrolling(page, size):
    page.set_viewport(1440, 900)
    attach_images(page, [(*size, 'Example.png')])
    click(page, '.image-preview')
    for width, height in [(1440, 900), (800, 700), (390, 700), (700, 390), (320, 620)]:
        page.set_viewport(width, height)
        assert_fitted(page)
        review_screenshots(page, f'image-preview-{size[0]}x{size[1]}-{width}')
    click(page, '.picture-close')
    assert page.eval("!dialog.open && view.images.length === 1")
    assert page.eval("document.activeElement.matches('.image-preview')")
    click(page, '.image-preview')
    # The native backdrop, outside the dialog's 16px inset, dismisses without removing the attachment.
    for kind in ('mousePressed', 'mouseReleased'):
        page.call('Input.dispatchMouseEvent', {'type': kind, 'x': 4, 'y': 4, 'button': 'left', 'clickCount': 1})
    page.wait_for("!dialog.open")
    assert page.eval("view.images.length") == 1
    click(page, '.image-preview')
    click(page, '.picture-stage img')
    assert page.eval("dialog.open")
    key(page, 'Escape')
    assert page.eval("!dialog.open")


def test_message_images_use_fitted_preview_and_preserve_other_dialogs(page):
    attach_images(page, [(2400, 800, 'wide.png')])
    page.eval("log.replaceChildren(userNode({text:'A wide image', pics:[view.images[0].url]}))")
    click(page, '#log .pics img')
    assert_fitted(page)
    key(page, 'Escape')
    page.eval("view.session = null; void choose('Ordinary dialog', 'Still a normal width', ['OK'])")
    page.wait_for("dialog.open && !dialog.classList.contains('picture')")
    assert page.eval("dialog.getBoundingClientRect().width") == 480
    key(page, 'Escape')


def test_broken_image_preview_can_be_closed(page):
    page.eval("view.images = [{name:'Missing.png', url:'data:image/png;base64,invalid'}]; drawThumbs()")
    click(page, '.image-preview')
    page.wait_for("Boolean(document.querySelector('.picture-error'))")
    page.eval("freehandLanguage('zh')")
    assert page.eval("dialog.querySelector('.picture-copy').disabled && dialog.querySelector('.picture-save').disabled")
    assert page.eval("document.querySelector('.picture-error').textContent") == '无法加载此图片。'
    assert page.eval("document.querySelector('.picture-close').getAttribute('aria-label')") == '关闭'
    click(page, '.picture-close')
    assert page.eval("!dialog.open && view.images.length === 1")


def picture_rect(page):
    page.wait_for("Boolean(document.querySelector('dialog.picture[open] .picture-stage img')?.naturalWidth) "
                  "&& document.querySelector('.picture-scale').textContent !== '—'")
    return page.eval("document.querySelector('dialog.picture[open] .picture-stage img')"
                     ".getBoundingClientRect().toJSON()")


def mouse(page, kind, x, y, count=1):
    page.call('Input.dispatchMouseEvent', {'type': kind, 'x': x, 'y': y, 'button': 'left', 'clickCount': count})


def test_image_zoom_controls_pan_keyboard_and_reopen(page):
    page.set_viewport(900, 700)
    attach_images(page, [(1800, 1200, 'Zoom me.png')])
    click(page, '.image-preview')
    fitted = picture_rect(page)
    click(page, '.picture-scale')
    assert page.eval('dialog.open')
    click(page, '.picture-zoom-in')
    assert picture_rect(page)['width'] == pytest.approx(fitted['width'] * 1.25, abs=1)
    click(page, '.picture-zoom-out')
    assert picture_rect(page)['width'] == pytest.approx(fitted['width'], abs=1)
    click(page, '.picture-actual')
    assert picture_rect(page)['width'] == 1800
    assert page.eval("document.querySelector('.picture-scale').textContent") == '100%'
    before = picture_rect(page)
    mouse(page, 'mousePressed', 450, 380)
    mouse(page, 'mouseMoved', 530, 440)
    mouse(page, 'mouseReleased', 530, 440)
    after = picture_rect(page)
    assert after['left'] - before['left'] == pytest.approx(80, abs=1)
    assert after['top'] - before['top'] == pytest.approx(60, abs=1)
    assert page.eval("dialog.open && !dialog.querySelector('.dragging')")
    review_screenshots(page, 'image-zoom-pan')
    key(page, 'ArrowRight')
    assert picture_rect(page)['left'] == pytest.approx(after['left'] - 40, abs=1)
    # Pointer capture survives leaving the picture, and panning cannot lose it outside the viewport.
    mouse(page, 'mousePressed', 450, 380)
    mouse(page, 'mouseMoved', -2000, -2000)
    mouse(page, 'mouseReleased', -2000, -2000)
    assert page.eval("dialog.open && !dialog.querySelector('.dragging')")
    assert page.eval("(() => {const a=dialog.querySelector('img').getBoundingClientRect(); "
                     "const b=dialog.querySelector('.picture-stage').getBoundingClientRect(); "
                     "return Math.abs(a.right-b.right)<1 && Math.abs(a.bottom-b.bottom)<1;})()")
    key(page, '0')
    assert_fitted(page)
    key(page, '+')
    assert picture_rect(page)['width'] == pytest.approx(fitted['width'] * 1.25, abs=1)
    key(page, '-')
    key(page, '1')
    assert picture_rect(page)['width'] == 1800
    for width, height in [(390, 700), (700, 390), (320, 620)]:
        page.set_viewport(width, height)
        assert picture_rect(page)['width'] == 1800
        assert page.eval("dialog.scrollWidth === dialog.clientWidth && dialog.scrollHeight === dialog.clientHeight")
        assert page.eval("[...dialog.querySelectorAll('button')].every(b => {const r=b.getBoundingClientRect(); "
                         "return r.left>=0 && r.right<=innerWidth && r.top>=0 && r.bottom<=innerHeight;})")
    click(page, '.picture-fit')
    assert_fitted(page)
    click(page, '.picture-zoom-in')
    key(page, 'Escape')
    click(page, '.image-preview')
    picture_rect(page)
    assert_fitted(page)
    assert page.eval("view.images.length === 1")


@pytest.mark.parametrize('pinch', [False, True])
def test_image_wheel_and_trackpad_zoom_at_pointer_without_zooming_page(page, pinch):
    page.set_viewport(900, 700)
    attach_images(page, [(1800, 1200, 'wheel.png')])
    click(page, '.image-preview')
    before = picture_rect(page)
    x, y = 530, before['top'] + before['height'] / 2
    page.call('Input.dispatchMouseEvent', {'type': 'mouseWheel', 'x': x, 'y': y, 'deltaX': 0, 'deltaY': -100,
                                         'modifiers': 2 if pinch else 0})
    page.wait_for(f"dialog.querySelector('img').getBoundingClientRect().width > {before['width'] + 10}")
    after = picture_rect(page)
    assert (x - after['left']) / after['width'] == pytest.approx((x - before['left']) / before['width'], abs=.002)
    assert (y - after['top']) / after['height'] == pytest.approx((y - before['top']) / before['height'], abs=.002)
    assert page.eval("visualViewport.scale === 1 && document.documentElement.scrollTop === 0")
    # A true double-click (including its captured pointer events) resets a zoomed image.
    for count in (1, 2):
        mouse(page, 'mousePressed', x, y, count)
        mouse(page, 'mouseReleased', x, y, count)
    assert_fitted(page)
    for count in (1, 2):
        mouse(page, 'mousePressed', x, y, count)
        mouse(page, 'mouseReleased', x, y, count)
    assert picture_rect(page)['width'] == 1800
    key(page, 'Escape')


def test_touch_pinch_zoom_and_cancel_keep_preview_open(page):
    page.set_viewport(390, 700)
    page.call('Emulation.setTouchEmulationEnabled', {'enabled': True, 'maxTouchPoints': 2})
    attach_images(page, [(1800, 1200, 'touch.png')])
    click(page, '.image-preview')
    before = picture_rect(page)
    y = before['top'] + before['height'] / 2
    for kind, left, right in [('touchStart', 145, 245), ('touchMove', 95, 295)]:
        page.call('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [
            {'x': left, 'y': y, 'id': 0}, {'x': right, 'y': y, 'id': 1}]})
    page.call('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
    assert picture_rect(page)['width'] == pytest.approx(before['width'] * 2, abs=1)
    assert page.eval("dialog.open && !dialog.querySelector('.dragging') && visualViewport.scale === 1")
    before = picture_rect(page)
    page.call('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': 195, 'y': y, 'id': 0}]})
    page.call('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': 225, 'y': y, 'id': 0}]})
    page.call('Input.dispatchTouchEvent', {'type': 'touchCancel', 'touchPoints': []})
    assert picture_rect(page)['left'] == pytest.approx(before['left'] + 30, abs=1)
    assert page.eval("dialog.open && !dialog.querySelector('.dragging')")
    click(page, '.picture-fit')
    assert_fitted(page)


def test_zoom_limits_localization_and_observer_cleanup(page):
    page.eval("window.activeObservers = 0; window.NativeResizeObserver = ResizeObserver; "
              "ResizeObserver = class extends NativeResizeObserver { "
              "observe(...args) { activeObservers++; super.observe(...args); } "
              "disconnect() { activeObservers--; super.disconnect(); } };")
    attach_images(page, [(100, 60, 'small.png')])
    click(page, '.image-preview')
    picture_rect(page)
    page.eval("for(let i=0;i<30;i++) dialog.querySelector('.picture-zoom-in').click()")
    assert picture_rect(page)['width'] == 800
    assert page.eval("dialog.querySelector('.picture-zoom-in').disabled")
    page.eval("for(let i=0;i<60;i++) dialog.querySelector('.picture-zoom-out').click()")
    assert picture_rect(page)['width'] == 5
    assert page.eval("dialog.querySelector('.picture-zoom-out').disabled")
    page.eval("freehandLanguage('zh')")
    assert page.eval("dialog.querySelector('.picture-zoom-in').getAttribute('aria-label')") == '放大'
    assert page.eval("dialog.querySelector('.picture-fit').title") == '适应窗口'
    click(page, '.picture-fit')
    review_screenshots(page, 'image-zoom-zh')
    assert page.eval("activeObservers") == 1
    page.eval("void confirmDialog('New question', 'No picture left', 'Continue')")
    page.wait_for("activeObservers === 0")
    assert page.eval("dialog.open && !dialog.classList.contains('picture')")
    key(page, '+')
    key(page, 'Escape')
    page.eval("ResizeObserver = NativeResizeObserver")


def attach_in_order(page, sizes):
    # Attachments arrive as their reads finish, so the smaller files would otherwise come first.
    attach_images(page, sizes)
    page.eval("(() => { const names = NAMES; "
              "view.images.sort((a, b) => names.indexOf(a.name) - names.indexOf(b.name)); drawThumbs(); })()"
              .replace("NAMES", json.dumps([size[2] for size in sizes])))
    page.wait_for("[...$('thumbs').querySelectorAll('img')].every(i => i.complete && i.naturalWidth)")


def shown_picture(page):
    return page.eval("[dialog.querySelector('.picture-name').textContent, "
                     "dialog.querySelector('.picture-count')?.textContent ?? null]")


def test_images_shown_together_step_with_buttons_and_arrow_keys(page):
    page.set_viewport(900, 700)
    attach_in_order(page, [(1800, 1200, 'one.png'), (600, 400, 'two.png'), (400, 900, 'three.png')])
    click(page, '.image-preview')
    assert_fitted(page)
    assert shown_picture(page) == ['one.png', '1 / 3']
    assert page.eval("dialog.querySelector('.picture-previous').disabled "
                     "&& !dialog.querySelector('.picture-next').disabled")
    key(page, 'ArrowLeft')                                   # nothing before the first
    assert shown_picture(page) == ['one.png', '1 / 3']
    key(page, 'ArrowRight')
    assert shown_picture(page) == ['two.png', '2 / 3']
    assert_fitted(page)
    assert picture_rect(page)['width'] == 600
    review_screenshots(page, 'image-step')
    click(page, '.picture-next')
    assert shown_picture(page) == ['three.png', '3 / 3']
    assert_fitted(page)
    # The button just pressed is disabled at the end; the keys still reach the viewer.
    assert page.eval("dialog.querySelector('.picture-next').disabled "
                     "&& document.activeElement === dialog.querySelector('.picture-previous')")
    key(page, 'ArrowRight')
    assert shown_picture(page) == ['three.png', '3 / 3']
    key(page, 'ArrowLeft')
    key(page, 'ArrowLeft')
    assert shown_picture(page) == ['one.png', '1 / 3']
    # A picture larger than the window keeps the arrows for panning, and the buttons still step.
    picture_rect(page)
    click(page, '.picture-actual')
    before = picture_rect(page)
    key(page, 'ArrowRight')
    assert picture_rect(page)['left'] == pytest.approx(before['left'] - 40, abs=1)
    assert shown_picture(page) == ['one.png', '1 / 3']
    click(page, '.picture-next')
    assert shown_picture(page) == ['two.png', '2 / 3']
    assert_fitted(page)
    page.eval("freehandLanguage('zh')")
    assert page.eval("dialog.querySelector('.picture-next').getAttribute('aria-label')") == '下一张'
    assert page.eval("dialog.querySelector('.picture-previous').title") == '上一张'
    for width, height in [(390, 700), (320, 620)]:
        page.set_viewport(width, height)
        assert_fitted(page)
        assert page.eval("[...dialog.querySelectorAll('button')].every(b => {const r=b.getBoundingClientRect(); "
                         "return r.left>=0 && r.right<=innerWidth && r.top>=0 && r.bottom<=innerHeight;})")
    key(page, 'Escape')
    assert page.eval("!dialog.open && view.images.length === 3")


def touch(page, kind, *points):
    page.call('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [
        {'x': x, 'y': y, 'id': i} for i, (x, y) in enumerate(points)]})


def swipe(page, start, end, finish='touchEnd'):
    touch(page, 'touchStart', start)
    touch(page, 'touchMove', end)
    touch(page, finish)


def test_touch_swipe_steps_through_images_that_fit_and_pans_a_zoomed_one(page):
    page.set_viewport(390, 700)
    page.call('Emulation.setTouchEmulationEnabled', {'enabled': True, 'maxTouchPoints': 2})
    attach_in_order(page, [(1800, 1200, 'one.png'), (600, 400, 'two.png'), (400, 900, 'three.png')])
    click(page, '.image-preview')
    assert_fitted(page)
    home = picture_rect(page)
    y = home['top'] + home['height'] / 2
    # The picture follows the finger, and a short or cancelled stroke springs back.
    touch(page, 'touchStart', (250, y))
    touch(page, 'touchMove', (150, y))
    assert picture_rect(page)['left'] == pytest.approx(home['left'] - 100, abs=1)
    assert page.eval("Boolean(dialog.querySelector('.picture-stage.dragging'))")
    touch(page, 'touchCancel')
    assert picture_rect(page)['left'] == pytest.approx(home['left'], abs=1)
    swipe(page, (250, y), (220, y))
    assert picture_rect(page)['left'] == pytest.approx(home['left'], abs=1)
    swipe(page, (200, y - 100), (140, y + 100))              # mostly downward: not a step
    assert shown_picture(page) == ['one.png', '1 / 3']
    # Nothing lies before the first: it gives a little and stays.
    touch(page, 'touchStart', (100, y))
    touch(page, 'touchMove', (220, y))
    assert picture_rect(page)['left'] == pytest.approx(home['left'] + 40, abs=1)
    touch(page, 'touchEnd')
    assert shown_picture(page) == ['one.png', '1 / 3']
    assert_fitted(page)
    swipe(page, (300, y), (180, y))
    assert shown_picture(page) == ['two.png', '2 / 3']
    assert_fitted(page)
    assert page.eval("!dialog.querySelector('.dragging')")
    # A stroke over the empty part of the stage steps too, and is not taken for a tap that closes the preview.
    blank = page.eval("dialog.querySelector('.picture-stage').getBoundingClientRect().top") + 20
    assert blank < picture_rect(page)['top']
    swipe(page, (300, blank), (180, blank))
    assert shown_picture(page) == ['three.png', '3 / 3']
    swipe(page, (300, y), (180, y))                          # nothing after the last
    assert page.eval("dialog.open") and shown_picture(page) == ['three.png', '3 / 3']
    swipe(page, (100, y), (220, y))
    swipe(page, (100, y), (220, y))
    assert shown_picture(page) == ['one.png', '1 / 3']
    # Two fingers pinch rather than step, and one finger pans the picture once it is larger than the window.
    touch(page, 'touchStart', (145, y))
    touch(page, 'touchMove', (125, y))
    touch(page, 'touchStart', (125, y), (245, y))
    touch(page, 'touchMove', (65, y), (305, y))
    touch(page, 'touchEnd')
    assert shown_picture(page) == ['one.png', '1 / 3']
    assert picture_rect(page)['width'] == pytest.approx(home['width'] * 2, abs=1)
    before = picture_rect(page)
    swipe(page, (300, y), (180, y))
    assert shown_picture(page) == ['one.png', '1 / 3']
    assert picture_rect(page)['left'] == pytest.approx(before['left'] - 120, abs=1)
    click(page, '.picture-next')
    assert shown_picture(page) == ['two.png', '2 / 3']
    key(page, 'Escape')


def test_touch_swipe_passes_a_broken_image_and_leaves_a_single_image_alone(page):
    page.set_viewport(390, 700)
    page.call('Emulation.setTouchEmulationEnabled', {'enabled': True, 'maxTouchPoints': 2})
    attach_in_order(page, [(300, 200, 'a.png'), (240, 240, 'c.png')])
    page.eval("""(() => {
      const [a, c] = view.images.map(image => image.url);
      void showPictures([{ url: a, title: 'a.png' }, { url: 'data:image/png;base64,AAAA', title: 'broken.png' },
                         { url: c, title: 'c.png' }], 0);
    })()""")
    assert_fitted(page)
    home = picture_rect(page)
    y = home['top'] + home['height'] / 2
    swipe(page, (300, y), (180, y))
    page.wait_for("Boolean(dialog.querySelector('.picture-error'))")
    assert shown_picture(page) == ['broken.png', '2 / 3']
    swipe(page, (300, y), (180, y))
    assert shown_picture(page) == ['c.png', '3 / 3']
    assert_fitted(page)
    key(page, 'Escape')
    page.eval("void showPicture(view.images[0].url, 'a.png')")
    assert_fitted(page)
    home = picture_rect(page)
    touch(page, 'touchStart', (300, y))
    touch(page, 'touchMove', (180, y))
    assert picture_rect(page)['left'] == pytest.approx(home['left'], abs=1)
    touch(page, 'touchEnd')
    assert page.eval("dialog.open") and shown_picture(page) == ['a.png', None]
    assert_fitted(page)


def test_stepping_stays_within_one_message_or_reply_and_passes_a_broken_image(page):
    attach_in_order(page, [(300, 200, 'a.png'), (200, 300, 'b.png'), (240, 240, 'c.png')])
    page.eval("""(() => {
      const [a, b, c] = view.images.map(image => image.url);
      const replies = [[a, b], [c]].map(urls => {
        const say = el('div', 'say');
        for (const url of urls) {
          const img = el('img', 'md-img');
          img.src = url; img.alt = 'reply image';
          say.append(img);
        }
        return say;
      });
      log.replaceChildren(userNode({text:'Two of them', pics:[a, b]}), ...replies);
    })()""")
    click(page, '#log .pics img:nth-child(2)')
    assert shown_picture(page) == ['attached image', '2 / 2']
    assert picture_rect(page)['width'] == 200
    key(page, 'ArrowLeft')
    assert picture_rect(page)['width'] == 300
    key(page, 'Escape')
    page.eval("viewPicture({target: document.querySelector('#log .say img')})")
    assert shown_picture(page) == ['reply image', '1 / 2']
    key(page, 'Escape')
    # One picture alone has nothing to step to.
    page.eval("viewPicture({target: document.querySelector('#log .say:last-child img')})")
    picture_rect(page)
    assert page.eval("!dialog.querySelector('.picture-step') && !dialog.querySelector('.picture-count')")
    key(page, 'ArrowRight')
    assert picture_rect(page)['width'] == 240
    key(page, 'Escape')
    page.eval("view.images.splice(1, 1, {name:'Missing.png', url:'data:image/png;base64,invalid'}); drawThumbs()")
    click(page, '.image-preview')
    picture_rect(page)
    key(page, 'ArrowRight')
    page.wait_for("Boolean(dialog.querySelector('.picture-error'))")
    assert shown_picture(page) == ['Missing.png', '2 / 3']
    assert page.eval("dialog.querySelector('.picture-zoom-in').disabled")
    key(page, 'ArrowRight')
    assert shown_picture(page) == ['c.png', '3 / 3']
    assert picture_rect(page)['width'] == 240
    assert page.eval("!dialog.querySelector('.picture-error')")


def test_image_actions_copy_original_pixels_and_save_current_attachment(page, tmp_path):
    page.set_viewport(800, 640)
    attach_in_order(page, [(1600, 900, 'wide.png'), (320, 480, 'portrait.png')])
    # Inspect the actual PNG and the download without touching the user's clipboard or Downloads folder.
    downloads = tmp_path / 'downloads'
    downloads.mkdir()
    page.call('Browser.setDownloadBehavior', {'behavior': 'allow', 'downloadPath': str(downloads)})
    page.eval("""window.copies = [];
      navigator.clipboard.write = async ([item]) => {
        const bitmap = await createImageBitmap(await item.getType('image/png'));
        copies.push([bitmap.width, bitmap.height]); bitmap.close();
      }""")
    click(page, '.image-preview')
    picture_rect(page)
    assert page.eval("dialog.querySelector('img').dispatchEvent(new MouseEvent('contextmenu', "
                     "{bubbles:true, cancelable:true}))"), 'Keep the browser image menu'
    click(page, '.picture-zoom-out')
    click(page, '.picture-copy')
    page.wait_for("copies.length === 1 && $('toasts').textContent.includes('Image copied')")
    key(page, 's', modifiers=2)
    wait_until((downloads / 'wide.png').is_file, what='first picture download')
    click(page, '.picture-next')
    picture_rect(page)
    key(page, 'c', modifiers=4)
    click(page, '.picture-save')
    page.wait_for('copies.length === 2')
    assert page.eval('copies') == [[1600, 900], [320, 480]]
    wait_until((downloads / 'portrait.png').is_file, what='next picture download')
    for name, data in page.eval('view.images.map(i => [i.name, i.data])'):
        assert (downloads / name).read_bytes() == base64.b64decode(data)
    page.eval("freehandLanguage('zh')")
    assert page.eval("dialog.querySelector('.picture-copy').title") == '复制图片'
    assert page.eval("dialog.querySelector('.picture-save').title") == '下载图片'
    assert page.eval('dialog.open')
