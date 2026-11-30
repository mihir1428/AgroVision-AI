<!DOCTYPE html>
<html lang="{{ app()->getLocale() }}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="csrf-token" content="{{ csrf_token() }}">
    <title>@yield('title', 'AgroVision AI')</title>
    <script>
    // Apply the saved appearance before the page paints to avoid a theme flash.
    (function () {
        try {
            document.documentElement.dataset.theme =
                localStorage.getItem('agrovision-theme') === 'dark' ? 'dark' : 'light';
        } catch (error) {
            document.documentElement.dataset.theme = 'light';
        }
    })();
    </script>
    <link rel="icon" type="image/svg+xml" href="/images/agrovision-logo.svg">
    <link rel="stylesheet" href="/css/app.css">
    <style>.language-switch{display:inline-flex;align-items:center;margin:0}.language-button{border:1px solid #b5c7b8;border-radius:999px;background:white;color:#176b3a;padding:7px 12px;white-space:nowrap;cursor:pointer;font:inherit;font-size:.83rem;font-weight:750}.language-button:focus-visible{outline:3px solid #239052}.nav-links{flex-wrap:wrap}.nav-inner{min-height:72px;height:auto;padding-top:8px;padding-bottom:8px}</style>
</head>
<body>
<nav class="nav">
    <div class="container nav-inner">
        <a class="brand" href="{{ route('home') }}"><img class="brand-logo" src="/images/agrovision-logo.svg" alt="" width="36" height="36"> <span>AgroVision AI</span></a>

        <div class="nav-links">
            <button id="themeToggle" class="nav-pill theme-toggle" type="button"
                    aria-pressed="false" aria-label="{{ __('Switch to Dark Mode') }}"
                    title="{{ __('Switch to Dark Mode') }}">
                <span id="themeToggleIcon" aria-hidden="true">☾</span>
                <span id="themeToggleLabel">{{ __('Dark Mode') }}</span>
            </button>
            <form class="language-switch" method="POST" action="{{ route('language.switch', app()->getLocale() === 'bn' ? 'en' : 'bn') }}">
                @csrf
                <button class="language-button nav-pill" type="submit" aria-label="{{ app()->getLocale() === 'bn' ? 'Switch to English' : 'বাংলায় দেখুন' }}">🌐 {{ app()->getLocale() === 'bn' ? 'English' : 'বাংলা' }}</button>
            </form>
            @auth
                <a class="nav-pill {{ request()->routeIs('dashboard') ? 'nav-pill-active' : '' }}" href="{{ route('dashboard') }}">{{ __('Dashboard') }}</a>
                <a class="nav-pill {{ request()->routeIs('predictions.create') ? 'nav-pill-active' : '' }}" href="{{ route('predictions.create') }}">{{ __('Scan Leaf') }}</a>
                <a class="nav-pill {{ request()->routeIs('predictions.index') || request()->routeIs('predictions.show') ? 'nav-pill-active' : '' }}" href="{{ route('predictions.index') }}">{{ __('History') }}</a>

                @if(auth()->user()->is_admin)
                    <a class="nav-pill {{ request()->routeIs('admin.*') ? 'nav-pill-active' : '' }}" href="{{ route('admin.dashboard') }}">{{ __('Admin') }}</a>
                @endif

                <div class="notification-wrap" id="notificationWrap">
                    <button type="button" class="notification-bell nav-pill nav-pill-icon" id="notificationBell" aria-label="{{ __('Notifications') }}" aria-expanded="false">
                        <span aria-hidden="true">🔔</span>
                        <span class="notification-count {{ $unreadNotificationCount > 0 ? '' : 'hidden' }}" id="notificationCount">
                            {{ $unreadNotificationCount }}
                        </span>
                    </button>

                    <div class="notification-menu hidden" id="notificationMenu">
                        <div class="notification-menu-head">
                            <strong>{{ __('Notifications') }}</strong>
                            @if($unreadNotificationCount > 0)
                                <form method="POST" action="{{ route('notifications.read-all') }}">
                                    @csrf
                                    <button class="link-button small-link">{{ __('Mark all read') }}</button>
                                </form>
                            @endif
                        </div>

                        <div id="notificationList">
                            @forelse($navNotifications as $notification)
                                @php($data = $notification->data)
                                <a
                                    class="notification-item {{ $notification->read_at ? '' : 'unread' }}"
                                    href="{{ $data['url'] ?? route('dashboard') }}"
                                    data-notification-id="{{ $notification->id }}"
                                >
                                    <strong>{{ __($data['title'] ?? 'AgroVision update') }}</strong>
                                    <span>{{ \App\Support\LocalizedNotification::message($data) }}</span>
                                    <small>{{ $notification->created_at?->diffForHumans() }}</small>
                                </a>
                            @empty
                                <div class="notification-empty" id="notificationEmpty">{{ __('No notifications yet.') }}</div>
                            @endforelse
                        </div>
                    </div>
                </div>

                <form method="POST" action="{{ route('logout') }}" class="inline">
                    @csrf
                    <button type="submit" class="nav-pill nav-pill-logout">{{ __('Logout') }}</button>
                </form>
            @else
                <a class="nav-pill {{ request()->routeIs('login') ? 'nav-pill-active' : '' }}" href="{{ route('login') }}">{{ __('Login') }}</a>
                <a class="nav-pill {{ request()->routeIs('register') ? 'nav-pill-active' : '' }}" href="{{ route('register') }}">{{ __('Create account') }}</a>
            @endauth
        </div>
    </div>
</nav>

<script>
(function () {
    const button = document.getElementById('themeToggle');
    const icon = document.getElementById('themeToggleIcon');
    const label = document.getElementById('themeToggleLabel');
    if (!button || !icon || !label) return;

    const messages = {
        dark: @json(__('Dark Mode')),
        light: @json(__('Light Mode')),
        toDark: @json(__('Switch to Dark Mode')),
        toLight: @json(__('Switch to Light Mode'))
    };

    function updateButton() {
        const dark = document.documentElement.dataset.theme === 'dark';
        icon.textContent = dark ? '☀' : '☾';
        label.textContent = dark ? messages.light : messages.dark;
        button.setAttribute('aria-label', dark ? messages.toLight : messages.toDark);
        button.setAttribute('title', dark ? messages.toLight : messages.toDark);
        button.setAttribute('aria-pressed', dark ? 'true' : 'false');
    }

    button.addEventListener('click', function () {
        const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
        document.documentElement.dataset.theme = next;
        try {
            localStorage.setItem('agrovision-theme', next);
        } catch (error) {
            // Switching still works for this page if browser storage is disabled.
        }
        updateButton();
    });

    updateButton();
})();
</script>

<main>
    @if(session('success'))
        <div class="container"><div class="alert success">{{ session('success') }}</div></div>
    @endif

    @if($errors->any())
        <div class="container">
            <div class="alert error">
                <strong>{{ __('Please fix the following:') }}</strong>
                <ul>@foreach($errors->all() as $error)<li>{{ $error }}</li>@endforeach</ul>
            </div>
        </div>
    @endif

    @yield('content')
</main>
@auth
@if(config('services.realtime.enabled', false))
<script src="{{ rtrim(config('services.realtime.client_url'), '/') }}/socket.io/socket.io.js"></script>
@endif
<script>
(function () {
    const wrap = document.getElementById('notificationWrap');
    const bell = document.getElementById('notificationBell');
    const menu = document.getElementById('notificationMenu');
    const count = document.getElementById('notificationCount');
    const list = document.getElementById('notificationList');
    const userId = @json(auth()->id());
    const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
    const notificationFetchUrl = @json(route('notifications.latest'));

    function setUnreadCount(value) {
        const number = Math.max(0, Number(value || 0));
        count.textContent = number;
        count.classList.toggle('hidden', number === 0);
    }

    function closeMenu() {
        menu?.classList.add('hidden');
        bell?.setAttribute('aria-expanded', 'false');
    }

    bell?.addEventListener('click', function (event) {
        event.stopPropagation();
        menu?.classList.toggle('hidden');
        bell.setAttribute('aria-expanded', menu?.classList.contains('hidden') ? 'false' : 'true');
    });

    document.addEventListener('click', function (event) {
        if (wrap && !wrap.contains(event.target)) closeMenu();
    });

    list?.addEventListener('click', async function (event) {
        const item = event.target.closest('[data-notification-id]');
        if (!item) return;

        const id = item.dataset.notificationId;
        if (!id || !item.classList.contains('unread')) return;

        event.preventDefault();
        const destination = item.href;

        try {
            const response = await fetch(`/notifications/${id}/read`, {
                method: 'POST',
                headers: {
                    'Accept': 'application/json',
                    'X-CSRF-TOKEN': csrf,
                },
            });

            if (response.ok) {
                const data = await response.json();
                item.classList.remove('unread');
                setUnreadCount(data.unread_count);
            }
        } catch (error) {
            console.warn('Could not mark notification as read.', error);
        } finally {
            window.location.href = destination;
        }
    });

    function prependNotification(notification, unreadCount) {
        if (!notification || !list) return;

        document.getElementById('notificationEmpty')?.remove();

        const item = document.createElement('a');
        item.className = 'notification-item unread';
        item.href = notification.url || '/dashboard';
        item.dataset.notificationId = notification.id || '';

        const title = document.createElement('strong');
        title.textContent = notification.title || @json(__('AgroVision update'));

        const message = document.createElement('span');
        message.textContent = notification.message || '';

        const time = document.createElement('small');
        time.textContent = 'just now';

        item.append(title, message, time);
        list.prepend(item);
        setUnreadCount(unreadCount ?? (Number(count.textContent || 0) + 1));
    }

    // Use the authenticated Laravel API; no Socket.IO service needed on Render.
    async function refreshNotifications() {
        try {
            const response = await fetch(notificationFetchUrl, {
                headers: { 'Accept': 'application/json' },
                credentials: 'same-origin',
                cache: 'no-store'
            });
            if (!response.ok) return;

            const data = await response.json();
            setUnreadCount(data.unread_count);
            if (!list || !Array.isArray(data.notifications)) return;

            const items = [];
            for (const notification of data.notifications) {
                const item = document.createElement('a');
                item.className = 'notification-item' + (notification.read ? '' : ' unread');
                const url = String(notification.url || '');
                item.href = url.startsWith('/') && !url.startsWith('//') ? url : '/dashboard';
                item.dataset.notificationId = notification.id || '';

                const title = document.createElement('strong');
                title.textContent = notification.title || @json(__('AgroVision update'));
                const message = document.createElement('span');
                message.textContent = notification.message || '';
                const time = document.createElement('small');
                time.textContent = notification.time || 'just now';
                item.append(title, message, time);
                items.push(item);
            }
            if (items.length === 0) {
                const empty = document.createElement('div');
                empty.id = 'notificationEmpty';
                empty.className = 'notification-empty';
                empty.textContent = @json(__('No notifications yet.'));
                items.push(empty);
            }
            list.replaceChildren(...items);
        } catch (error) {
            console.debug('Notification polling unavailable.', error);
        }
    }

    refreshNotifications();
    setInterval(refreshNotifications, 12000);

    if (@json(config('services.realtime.enabled', false)) && typeof io === 'function') {
        const socket = io(@json(config('services.realtime.client_url')));
        window.agrovisionSocket = socket;

        socket.on('connect', function () {
            socket.emit('join-user', userId);
        });

        socket.on('notification-received', function (payload) {
            prependNotification(payload?.notification, payload?.unread_count);
        });

        socket.on('connect_error', function (error) {
            console.warn('Realtime notification service unavailable.', error?.message || error);
        });
    }
})();
</script>
@endauth

@stack('scripts')
</body>
</html>
