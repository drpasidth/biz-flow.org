# -*- coding: utf-8 -*-
"""Software storefront drag-and-drop layout builder."""
from __future__ import annotations

import json
from typing import Any

from django.contrib import messages
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, render

from .models import EcommerceSetting, StorefrontBlock

BLOCK_TYPE_META = {
    StorefrontBlock.BLOCK_HERO: {'label': 'Hero', 'icon': 'bi-layout-sidebar-inset'},
    StorefrontBlock.BLOCK_HEADING: {'label': 'หัวข้อ', 'icon': 'bi-type-h1'},
    StorefrontBlock.BLOCK_TEXT: {'label': 'ข้อความ', 'icon': 'bi-text-paragraph'},
    StorefrontBlock.BLOCK_IMAGE: {'label': 'รูปภาพ', 'icon': 'bi-image'},
    StorefrontBlock.BLOCK_FEATURES: {'label': 'คุณสมบัติ', 'icon': 'bi-grid'},
    StorefrontBlock.BLOCK_PRODUCTS: {'label': 'แพ็กเกจ', 'icon': 'bi-box-seam'},
    StorefrontBlock.BLOCK_CONTACT: {'label': 'ติดต่อ', 'icon': 'bi-envelope'},
    StorefrontBlock.BLOCK_CTA: {'label': 'ปุ่ม CTA', 'icon': 'bi-cursor'},
    StorefrontBlock.BLOCK_SPACER: {'label': 'ช่องว่าง', 'icon': 'bi-arrows-expand'},
}


def _blocks_qs(tenant, style='software', page_key='home'):
    return StorefrontBlock.objects.filter(
        tenant=tenant,
        storefront_style=style,
        page_key=page_key,
    ).order_by('sort_order', 'id')


def seed_software_home_blocks(tenant, setting: EcommerceSetting | None = None) -> list[StorefrontBlock]:
    """Create default Software layout from EcommerceSetting when empty."""
    if _blocks_qs(tenant).exists():
        return list(_blocks_qs(tenant))

    setting = setting or EcommerceSetting.objects.filter(
        tenant=tenant, storefront_style='software',
    ).first()

    feature_items = []
    if setting and hasattr(setting, 'get_services'):
        for svc in setting.get_services('th') or []:
            feature_items.append({
                'title': svc.get('title') or '',
                'title_en': '',
                'text': svc.get('text') or '',
                'text_en': '',
            })
    if not feature_items:
        feature_items = [
            {
                'title': 'ใช้งานบนคลาวด์', 'title_en': 'Cloud-based',
                'text': 'เข้าใช้งานผ่านอินเทอร์เน็ต ไม่ต้องลงโปรแกรมที่เครื่อง',
                'text_en': 'Access online—no local install',
            },
            {
                'title': 'ใช้งานง่าย', 'title_en': 'Easy to use',
                'text': 'ออกแบบให้เริ่มงานได้โดยไม่ต้องมีพื้นฐานเฉพาะทาง',
                'text_en': 'Start quickly without specialist training',
            },
            {
                'title': 'ทำงานได้ทุกที่', 'title_en': 'Work anywhere',
                'text': 'เปิดดูงานจากคอมพิวเตอร์หรือมือถือที่มีอินเทอร์เน็ต',
                'text_en': 'Use from desktop or mobile',
            },
            {
                'title': 'ออกเอกสารเร็ว', 'title_en': 'Fast documents',
                'text': 'จัดทำเอกสารธุรกิจได้ในไม่กี่ขั้นตอน',
                'text_en': 'Create business docs in a few steps',
            },
        ]

    def _g(attr, default=''):
        if not setting:
            return default
        return (getattr(setting, attr, None) or default) or default

    specs = [
        {
            'block_type': StorefrontBlock.BLOCK_HERO,
            'sort_order': 10,
            'title': _g('hero_title', 'เปลี่ยนงานธุรกิจให้เป็นเรื่องง่าย'),
            'title_en': _g('hero_title_en'),
            'subtitle': _g('hero_eyebrow', 'ซอฟต์แวร์ออนไลน์'),
            'subtitle_en': _g('hero_eyebrow_en'),
            'body': _g(
                'hero_subtitle',
                'ใช้งานง่าย ใช้งานได้ทุกที่ และครบฟังก์ชันสำหรับขายซอฟต์แวร์ให้ลูกค้าเลือกแพ็กเกจได้ทันที',
            ),
            'body_en': _g('hero_subtitle_en'),
            'link_url': '#pricing',
            'link_label': _g('hero_cta_label', 'ดูราคาแพ็กเกจ'),
            'link_label_en': _g('hero_cta_label_en'),
            'settings': {
                'side_title': _g('about_title', 'ขายได้เฉพาะซอฟต์แวร์'),
                'side_title_en': _g('about_title_en'),
                'side_text': _g('about_text', 'หน้านี้นำเสนอแพ็กเกจซอฟต์แวร์ ไม่มีสินค้าทั่วไปในคลัง'),
                'side_text_en': _g('about_text_en'),
                'secondary_cta_label': 'ดูคุณสมบัติ',
                'secondary_cta_url': '#features',
            },
        },
        {
            'block_type': StorefrontBlock.BLOCK_FEATURES,
            'sort_order': 20,
            'title': 'คุณสมบัติของซอฟต์แวร์',
            'title_en': 'Software features',
            'subtitle': 'จัดชุดความสามารถให้ลูกค้าเข้าใจก่อนเลือกแพ็กเกจ',
            'subtitle_en': 'Highlight capabilities before customers pick a plan',
            'settings': {'items': feature_items, 'anchor': 'features'},
        },
        {
            'block_type': StorefrontBlock.BLOCK_PRODUCTS,
            'sort_order': 30,
            'title': 'ราคาและบริการ',
            'title_en': 'Pricing & plans',
            'subtitle': 'เลือกแพ็กเกจซอฟต์แวร์ที่ต้องการ แล้วสั่งซื้อได้จากหน้านี้',
            'subtitle_en': 'Choose a software plan and order here',
            'settings': {
                'anchor': 'pricing',
                'show_catalog': True,
                'items': [],
            },
        },
        {
            'block_type': StorefrontBlock.BLOCK_CONTACT,
            'sort_order': 40,
            'title': 'ติดต่อเรา',
            'title_en': 'Contact us',
            'body': _g('contact_text', 'ส่งข้อความถึงทีมงานเพื่อขอทดลองใช้หรือสอบถามแพ็กเกจ'),
            'body_en': _g('contact_text_en'),
            'settings': {'anchor': 'contact'},
        },
    ]

    created = []
    for spec in specs:
        block = StorefrontBlock(tenant=tenant, storefront_style='software', page_key='home', **spec)
        block.save()
        created.append(block)
    return created


def get_storefront_blocks(tenant, style='software', page_key='home', *, lang='th', visible_only=True):
    qs = _blocks_qs(tenant, style, page_key)
    if visible_only:
        qs = qs.filter(is_visible=True)
    blocks = list(qs)
    for b in blocks:
        b.display_title = b.localized('title', lang)
        b.display_subtitle = b.localized('subtitle', lang)
        b.display_body = b.localized('body', lang)
        b.display_link_label = b.localized('link_label', lang)
        b.display_features = b.feature_items(lang) if b.block_type == StorefrontBlock.BLOCK_FEATURES else []
        b.display_packages = (
            _package_items_display(b, lang) if b.block_type == StorefrontBlock.BLOCK_PRODUCTS else []
        )
        settings = b.settings or {}
        b.show_catalog_products = bool(settings.get('show_catalog', False)) if b.block_type == StorefrontBlock.BLOCK_PRODUCTS else False
        b.purchase_link = (
            (settings.get('purchase_link') or 'https://biz-flow.org').strip()
            if b.block_type == StorefrontBlock.BLOCK_PRODUCTS else ''
        )
        if lang == 'en':
            b.display_side_title = (settings.get('side_title_en') or settings.get('side_title') or '').strip()
            b.display_side_text = (settings.get('side_text_en') or settings.get('side_text') or '').strip()
        else:
            b.display_side_title = (settings.get('side_title') or '').strip()
            b.display_side_text = (settings.get('side_text') or '').strip()
        b.anchor = (settings.get('anchor') or '').strip()
        b.spacer_height = int(settings.get('height') or 48)
        b.image_align = (settings.get('align') or 'center').strip()
        b.image_max_height = int(settings.get('max_height') or (420 if b.block_type == StorefrontBlock.BLOCK_HERO else 320))
        b.hero_image_layout = (settings.get('image_layout') or 'side').strip()
        display_mode = (settings.get('image_display') or 'all').strip()
        if display_mode not in ('all', 'carousel'):
            display_mode = 'all'
        b.hero_image_display = display_mode
        b.hero_lightbox = bool(settings.get('lightbox', True)) if b.block_type == StorefrontBlock.BLOCK_HERO else False
        b.secondary_cta_label = (settings.get('secondary_cta_label') or '').strip()
        b.secondary_cta_url = (settings.get('secondary_cta_url') or '#features').strip()
        # Hero / block images: collect up to 3 (upload preferred, else URL)
        urls = []
        for field_name, url_key in (
            ('image', 'image_url'),
            ('image_2', 'image_url_2'),
            ('image_3', 'image_url_3'),
        ):
            url = ''
            try:
                img = getattr(b, field_name, None)
                if img:
                    url = img.url
            except Exception:
                url = ''
            if not url:
                url = (settings.get(url_key) or '').strip()
            if url:
                urls.append(url)
        b.display_image_urls = urls
        b.display_image_url = urls[0] if urls else ''
        b.hero_image_count = len(urls)
    return blocks


def _parse_feature_items(request) -> list[dict[str, str]]:
    titles = request.POST.getlist('feat_title')
    titles_en = request.POST.getlist('feat_title_en')
    texts = request.POST.getlist('feat_text')
    texts_en = request.POST.getlist('feat_text_en')
    n = max(len(titles), len(texts), len(titles_en), len(texts_en))
    items = []
    for i in range(n):
        title = (titles[i] if i < len(titles) else '').strip()
        text = (texts[i] if i < len(texts) else '').strip()
        title_en = (titles_en[i] if i < len(titles_en) else '').strip()
        text_en = (texts_en[i] if i < len(texts_en) else '').strip()
        if title or text or title_en or text_en:
            items.append({
                'title': title,
                'title_en': title_en,
                'text': text,
                'text_en': text_en,
            })
    return items


def _parse_package_items(request) -> list[dict[str, str]]:
    """Manual pricing cards for the products block."""
    titles = request.POST.getlist('pkg_title')
    titles_en = request.POST.getlist('pkg_title_en')
    prices = request.POST.getlist('pkg_price')
    units = request.POST.getlist('pkg_unit')
    texts = request.POST.getlist('pkg_text')
    texts_en = request.POST.getlist('pkg_text_en')
    buttons = request.POST.getlist('pkg_button')
    buttons_en = request.POST.getlist('pkg_button_en')
    links = request.POST.getlist('pkg_link')
    n = max(len(titles), len(prices), len(texts), len(titles_en), len(texts_en), len(buttons), len(links))
    items = []
    for i in range(n):
        title = (titles[i] if i < len(titles) else '').strip()
        title_en = (titles_en[i] if i < len(titles_en) else '').strip()
        price = (prices[i] if i < len(prices) else '').strip()
        unit = (units[i] if i < len(units) else '').strip()
        text = (texts[i] if i < len(texts) else '').strip()
        text_en = (texts_en[i] if i < len(texts_en) else '').strip()
        button = (buttons[i] if i < len(buttons) else '').strip()
        button_en = (buttons_en[i] if i < len(buttons_en) else '').strip()
        link = (links[i] if i < len(links) else '').strip()
        if title or title_en or price or text or text_en:
            items.append({
                'title': title,
                'title_en': title_en,
                'price': price,
                'unit': unit,
                'text': text,
                'text_en': text_en,
                'button': button or 'สั่งซื้อ / ติดต่อ',
                'button_en': button_en,
                'link': link or '#contact',
            })
    return items


def _package_items_display(block, lang='th') -> list[dict[str, str]]:
    raw = (block.settings or {}).get('items') or []
    out = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        title = ((row.get('title_en') if lang == 'en' else None) or row.get('title') or '').strip()
        text = ((row.get('text_en') if lang == 'en' else None) or row.get('text') or '').strip()
        button = ((row.get('button_en') if lang == 'en' else None) or row.get('button') or '').strip()
        price = (row.get('price') or '').strip()
        unit = (row.get('unit') or '').strip()
        link = (row.get('link') or '#contact').strip()
        if not title and not price and not text:
            continue
        out.append({
            'title': title or 'Package',
            'price': price,
            'unit': unit,
            'text': text,
            'button': button or ('Contact' if lang == 'en' else 'สั่งซื้อ / ติดต่อ'),
            'link': link or '#contact',
        })
    return out


def ecommerce_layout_builder_view(request):
    """Visual drag-and-drop layout editor for Software storefront."""
    from .views import (
        _ecommerce_style_setting,
        get_ecommerce_setting_safe,
        tenant_redirect,
        tenant_redirect_with_query,
    )

    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    style = (request.GET.get('style') or request.POST.get('style') or 'software').strip()
    if style != 'software':
        messages.info(request, 'ตัวสร้างเลย์เอาต์แบบลากวางรองรับสไตล์ Software Sales ก่อน')
        return tenant_redirect_with_query(request, 'accounting:ecommerce_settings', {'style': style})

    setting = _ecommerce_style_setting(tenant, 'software', create=True)
    blocks = list(_blocks_qs(tenant, 'software', 'home'))
    if not blocks:
        blocks = seed_software_home_blocks(tenant, setting)

    editing = None
    edit_id = (request.GET.get('edit') or '').strip()
    if edit_id.isdigit():
        editing = StorefrontBlock.objects.filter(tenant=tenant, pk=int(edit_id)).first()

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'reorder':
            order_raw = (request.POST.get('order') or '').strip()
            try:
                ids = [int(x) for x in json.loads(order_raw)]
            except (TypeError, ValueError, json.JSONDecodeError):
                return HttpResponseBadRequest('invalid order')
            id_set = set(ids)
            owned = {
                b.id: b for b in StorefrontBlock.objects.filter(tenant=tenant, id__in=id_set)
            }
            for idx, bid in enumerate(ids):
                block = owned.get(bid)
                if block:
                    block.sort_order = (idx + 1) * 10
                    block.save(update_fields=['sort_order', 'updated_at'])
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'ok': True})
            messages.success(request, 'จัดลำดับบล็อกแล้ว')
            return tenant_redirect(request, 'accounting:ecommerce_layout_builder')

        if action == 'add_block':
            block_type = (request.POST.get('block_type') or '').strip()
            valid = {c[0] for c in StorefrontBlock.BLOCK_TYPE_CHOICES}
            if block_type not in valid:
                messages.error(request, 'ประเภทบล็อกไม่ถูกต้อง')
                return tenant_redirect(request, 'accounting:ecommerce_layout_builder')
            max_order = (
                _blocks_qs(tenant).order_by('-sort_order').values_list('sort_order', flat=True).first()
                or 0
            )
            defaults: dict[str, Any] = {
                'tenant': tenant,
                'storefront_style': 'software',
                'page_key': 'home',
                'block_type': block_type,
                'sort_order': max_order + 10,
                'is_visible': True,
            }
            if block_type == StorefrontBlock.BLOCK_HEADING:
                defaults['title'] = 'หัวข้อใหม่'
            elif block_type == StorefrontBlock.BLOCK_TEXT:
                defaults['body'] = 'พิมพ์ข้อความที่นี่'
            elif block_type == StorefrontBlock.BLOCK_CTA:
                defaults['title'] = 'พร้อมเริ่มใช้งาน?'
                defaults['link_url'] = '#pricing'
                defaults['link_label'] = 'ดูแพ็กเกจ'
            elif block_type == StorefrontBlock.BLOCK_SPACER:
                defaults['settings'] = {'height': 48}
            elif block_type == StorefrontBlock.BLOCK_FEATURES:
                defaults['title'] = 'คุณสมบัติ'
                defaults['settings'] = {
                    'items': [{'title': 'รายการ 1', 'text': 'รายละเอียด'}],
                    'anchor': 'features',
                }
            elif block_type == StorefrontBlock.BLOCK_PRODUCTS:
                defaults['title'] = 'ราคาและบริการ'
                defaults['settings'] = {
                    'anchor': 'pricing',
                    'show_catalog': False,
                    'purchase_link': 'https://biz-flow.org',
                    'items': [
                        {
                            'title': 'แพ็กเกจเริ่มต้น',
                            'title_en': 'Starter',
                            'price': '1,990',
                            'unit': 'เดือน',
                            'text': 'เหมาะสำหรับธุรกิจเริ่มต้น',
                            'text_en': 'For small teams getting started',
                            'button': 'ติดต่อสั่งซื้อ',
                            'button_en': 'Contact us',
                            'link': '#contact',
                        },
                    ],
                }
            elif block_type == StorefrontBlock.BLOCK_CONTACT:
                defaults['title'] = 'ติดต่อเรา'
                defaults['settings'] = {'anchor': 'contact'}
            elif block_type == StorefrontBlock.BLOCK_HERO:
                defaults['title'] = 'หัวข้อหลัก'
                defaults['subtitle'] = 'คำโปรย'
                defaults['body'] = 'คำอธิบายสั้น ๆ'
                defaults['link_url'] = '#pricing'
                defaults['link_label'] = 'เริ่มต้น'
                defaults['settings'] = {'anchor': 'hero'}
            block = StorefrontBlock.objects.create(**defaults)
            messages.success(
                request,
                f'เพิ่มบล็อก {dict(StorefrontBlock.BLOCK_TYPE_CHOICES).get(block_type)} แล้ว',
            )
            return tenant_redirect_with_query(
                request, 'accounting:ecommerce_layout_builder', {'edit': str(block.id)},
            )

        if action == 'delete_block':
            block = get_object_or_404(StorefrontBlock, pk=request.POST.get('block_id'), tenant=tenant)
            block.delete()
            messages.success(request, 'ลบบล็อกแล้ว')
            return tenant_redirect(request, 'accounting:ecommerce_layout_builder')

        if action == 'toggle_visible':
            block = get_object_or_404(StorefrontBlock, pk=request.POST.get('block_id'), tenant=tenant)
            block.is_visible = not block.is_visible
            block.save(update_fields=['is_visible', 'updated_at'])
            messages.success(request, 'อัปเดตการแสดงผลบล็อกแล้ว')
            return tenant_redirect_with_query(
                request, 'accounting:ecommerce_layout_builder', {'edit': str(block.id)},
            )

        if action == 'save_block':
            block = get_object_or_404(StorefrontBlock, pk=request.POST.get('block_id'), tenant=tenant)
            block.title = (request.POST.get('title') or '').strip()
            block.title_en = (request.POST.get('title_en') or '').strip()
            block.subtitle = (request.POST.get('subtitle') or '').strip()
            block.subtitle_en = (request.POST.get('subtitle_en') or '').strip()
            block.body = (request.POST.get('body') or '').strip()
            block.body_en = (request.POST.get('body_en') or '').strip()
            block.link_url = (request.POST.get('link_url') or '').strip()
            block.link_label = (request.POST.get('link_label') or '').strip()
            block.link_label_en = (request.POST.get('link_label_en') or '').strip()
            block.is_visible = request.POST.get('is_visible') == '1'

            def _save_slot(file_key, clear_key, field_name):
                uploaded = request.FILES.get(file_key)
                if uploaded:
                    setattr(block, field_name, uploaded)
                elif request.POST.get(clear_key) == '1':
                    current = getattr(block, field_name, None)
                    if current:
                        current.delete(save=False)
                    setattr(block, field_name, None)

            _save_slot('image', 'clear_image', 'image')
            _save_slot('image_2', 'clear_image_2', 'image_2')
            _save_slot('image_3', 'clear_image_3', 'image_3')

            settings = dict(block.settings or {})
            if block.block_type == StorefrontBlock.BLOCK_FEATURES:
                settings['items'] = _parse_feature_items(request)
                settings['anchor'] = (request.POST.get('anchor') or 'features').strip() or 'features'
            elif block.block_type == StorefrontBlock.BLOCK_HERO:
                settings['side_title'] = (request.POST.get('side_title') or '').strip()
                settings['side_title_en'] = (request.POST.get('side_title_en') or '').strip()
                settings['side_text'] = (request.POST.get('side_text') or '').strip()
                settings['side_text_en'] = (request.POST.get('side_text_en') or '').strip()
                settings['secondary_cta_label'] = (request.POST.get('secondary_cta_label') or '').strip()
                settings['secondary_cta_url'] = (request.POST.get('secondary_cta_url') or '#features').strip()
                settings['image_layout'] = (request.POST.get('image_layout') or 'side').strip()
                if settings['image_layout'] not in ('side', 'wide', 'full'):
                    settings['image_layout'] = 'side'
                settings['image_display'] = (request.POST.get('image_display') or 'all').strip()
                if settings['image_display'] not in ('all', 'carousel'):
                    settings['image_display'] = 'all'
                try:
                    settings['max_height'] = max(120, min(900, int(request.POST.get('hero_max_height') or 420)))
                except (TypeError, ValueError):
                    settings['max_height'] = 420
                settings['lightbox'] = request.POST.get('hero_lightbox') == '1'

                def _clean_url(raw):
                    u = (raw or '').strip()
                    if u and not u.lower().startswith(('http://', 'https://', '/')):
                        return ''
                    return u

                for post_key, setting_key, file_key, field_name in (
                    ('image_url', 'image_url', 'image', 'image'),
                    ('image_url_2', 'image_url_2', 'image_2', 'image_2'),
                    ('image_url_3', 'image_url_3', 'image_3', 'image_3'),
                ):
                    url = _clean_url(request.POST.get(post_key))
                    if request.FILES.get(file_key):
                        url = ''  # prefer upload
                    settings[setting_key] = url
            elif block.block_type == StorefrontBlock.BLOCK_SPACER:
                try:
                    settings['height'] = max(8, min(240, int(request.POST.get('spacer_height') or 48)))
                except (TypeError, ValueError):
                    settings['height'] = 48
            elif block.block_type == StorefrontBlock.BLOCK_PRODUCTS:
                settings['items'] = _parse_package_items(request)
                settings['anchor'] = (request.POST.get('anchor') or 'pricing').strip() or 'pricing'
                settings['show_catalog'] = request.POST.get('show_catalog') == '1'
                settings['purchase_link'] = (
                    request.POST.get('purchase_link') or 'https://biz-flow.org'
                ).strip()
            elif block.block_type == StorefrontBlock.BLOCK_CONTACT:
                settings['anchor'] = (request.POST.get('anchor') or '').strip()
            elif block.block_type == StorefrontBlock.BLOCK_IMAGE:
                settings['align'] = (request.POST.get('align') or 'center').strip()
                try:
                    settings['max_height'] = max(80, min(640, int(request.POST.get('max_height') or 320)))
                except (TypeError, ValueError):
                    settings['max_height'] = 320
            block.settings = settings
            block.save()
            messages.success(request, 'บันทึกบล็อกแล้ว')
            return tenant_redirect_with_query(
                request, 'accounting:ecommerce_layout_builder', {'edit': str(block.id)},
            )

        if action == 'reset_layout':
            _blocks_qs(tenant).delete()
            seed_software_home_blocks(tenant, setting)
            messages.success(request, 'รีเซ็ตเลย์เอาต์เป็นค่าเริ่มต้นแล้ว')
            return tenant_redirect(request, 'accounting:ecommerce_layout_builder')

    for b in blocks:
        meta = BLOCK_TYPE_META.get(b.block_type, {})
        b.type_label = meta.get('label', b.block_type)
        b.type_icon = meta.get('icon', 'bi-square')

    return render(request, 'accounting/ecommerce_layout_builder.html', {
        'section': 'ecommerce_settings',
        'setting': setting,
        'blocks': blocks,
        'editing': editing,
        'block_type_choices': StorefrontBlock.BLOCK_TYPE_CHOICES,
        'active_setting': get_ecommerce_setting_safe(tenant),
    })
