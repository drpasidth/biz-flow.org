/**
 * Mobile camera / gallery attach for payment vouchers (and similar forms).
 * Widgets: .js-mobile-attach with camera + file pickers; compresses photos before upload.
 */
(function (global) {
    'use strict';

    var MAX_EDGE = 1920;
    var JPEG_QUALITY = 0.82;

    function bytesLabel(n) {
        if (n < 1024) return n + ' B';
        if (n < 1024 * 1024) return (n / 1024).toFixed(0) + ' KB';
        return (n / (1024 * 1024)).toFixed(1) + ' MB';
    }

    function isImageFile(file) {
        return file && ((file.type || '').indexOf('image/') === 0 ||
            /\.(jpe?g|png|gif|webp|heic|heif)$/i.test(file.name || ''));
    }

    function compressImage(file) {
        return new Promise(function (resolve) {
            if (!isImageFile(file) || !file.type || file.type.indexOf('image/') !== 0) {
                resolve(file);
                return;
            }
            // Skip tiny files / non-browser-decodable (e.g. HEIC on some Android)
            if (file.size < 350 * 1024) {
                resolve(file);
                return;
            }
            var url = URL.createObjectURL(file);
            var img = new Image();
            img.onload = function () {
                URL.revokeObjectURL(url);
                var w = img.naturalWidth || img.width;
                var h = img.naturalHeight || img.height;
                if (!w || !h) {
                    resolve(file);
                    return;
                }
                var scale = Math.min(1, MAX_EDGE / Math.max(w, h));
                var cw = Math.max(1, Math.round(w * scale));
                var ch = Math.max(1, Math.round(h * scale));
                var canvas = document.createElement('canvas');
                canvas.width = cw;
                canvas.height = ch;
                var ctx = canvas.getContext('2d');
                if (!ctx) {
                    resolve(file);
                    return;
                }
                ctx.drawImage(img, 0, 0, cw, ch);
                canvas.toBlob(function (blob) {
                    if (!blob || blob.size >= file.size) {
                        resolve(file);
                        return;
                    }
                    var base = (file.name || 'photo').replace(/\.[^.]+$/, '');
                    var out = new File([blob], base + '.jpg', {
                        type: 'image/jpeg',
                        lastModified: Date.now()
                    });
                    resolve(out);
                }, 'image/jpeg', JPEG_QUALITY);
            };
            img.onerror = function () {
                URL.revokeObjectURL(url);
                resolve(file);
            };
            img.src = url;
        });
    }

    function compressAll(files) {
        var list = Array.prototype.slice.call(files || []);
        return Promise.all(list.map(compressImage));
    }

    function getStore(root) {
        if (!root._attachStore) {
            root._attachStore = [];
        }
        return root._attachStore;
    }

    function syncInput(root) {
        var input = root.querySelector('.js-attach-file-input');
        var store = getStore(root);
        var dt = new DataTransfer();
        store.forEach(function (f) { dt.items.add(f); });
        input.files = dt.files;
        renderPreview(root);
    }

    function renderPreview(root) {
        var box = root.querySelector('.js-attach-preview');
        var clearBtn = root.querySelector('.js-attach-clear');
        var store = getStore(root);
        box.innerHTML = '';
        if (clearBtn) {
            clearBtn.classList.toggle('d-none', store.length === 0);
        }
        store.forEach(function (file, idx) {
            var card = document.createElement('div');
            card.className = 'border rounded p-1 bg-light';
            card.style.width = '92px';
            card.style.fontSize = '11px';

            if (isImageFile(file) && file.type && file.type.indexOf('image/') === 0) {
                var img = document.createElement('img');
                img.alt = file.name;
                img.style.width = '100%';
                img.style.height = '64px';
                img.style.objectFit = 'cover';
                img.style.borderRadius = '4px';
                img.src = URL.createObjectURL(file);
                card.appendChild(img);
            } else {
                var icon = document.createElement('div');
                icon.className = 'text-center py-3 text-muted';
                icon.textContent = 'PDF';
                card.appendChild(icon);
            }

            var name = document.createElement('div');
            name.className = 'text-truncate mt-1';
            name.title = file.name;
            name.textContent = file.name;
            card.appendChild(name);

            var meta = document.createElement('div');
            meta.className = 'text-muted';
            meta.textContent = bytesLabel(file.size);
            card.appendChild(meta);

            var rm = document.createElement('button');
            rm.type = 'button';
            rm.className = 'btn btn-link btn-sm p-0 text-danger';
            rm.textContent = 'ลบ';
            rm.addEventListener('click', function () {
                store.splice(idx, 1);
                syncInput(root);
            });
            card.appendChild(rm);
            box.appendChild(card);
        });
    }

    function addFiles(root, fileList) {
        var multiple = root.getAttribute('data-multiple') === '1';
        var store = getStore(root);
        return compressAll(fileList).then(function (files) {
            if (!multiple) {
                store.length = 0;
                if (files[0]) store.push(files[0]);
            } else {
                files.forEach(function (f) { store.push(f); });
            }
            syncInput(root);
        });
    }

    function bindWidget(root) {
        if (root._attachBound) return;
        root._attachBound = true;
        var camBtn = root.querySelector('.js-attach-camera');
        var pickBtn = root.querySelector('.js-attach-pick');
        var clearBtn = root.querySelector('.js-attach-clear');
        var camInput = root.querySelector('.js-attach-camera-input');
        var fileInput = root.querySelector('.js-attach-file-input');

        if (camBtn && camInput) {
            camBtn.addEventListener('click', function () { camInput.click(); });
            camInput.addEventListener('change', function () {
                if (camInput.files && camInput.files.length) {
                    addFiles(root, camInput.files).finally(function () {
                        camInput.value = '';
                    });
                }
            });
        }
        if (pickBtn && fileInput) {
            pickBtn.addEventListener('click', function () { fileInput.click(); });
            fileInput.addEventListener('change', function () {
                if (fileInput.files && fileInput.files.length) {
                    addFiles(root, fileInput.files);
                }
            });
        }
        if (clearBtn) {
            clearBtn.addEventListener('click', function () {
                getStore(root).length = 0;
                syncInput(root);
            });
        }
    }

    function init(scope) {
        var root = scope || document;
        root.querySelectorAll('.js-mobile-attach').forEach(bindWidget);
    }

    global.MobileFileAttach = { init: init };
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { init(document); });
    } else {
        init(document);
    }
})(window);
