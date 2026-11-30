@extends('layouts.app')
@section('title', 'Manage Users')

@section('content')
<section class="section">
    <div class="container">
        <div class="page-head">
            <div>
                <span class="eyebrow">{{ __('ADMINISTRATION') }}</span>
                <h1>{{ __('User management') }}</h1>
                <p>{{ __('Review accounts, block access, or permanently remove regular users.') }}</p>
            </div>
            <x-back-link :href="route('admin.dashboard')" :label="__('Back to admin')" />
        </div>

        <div class="panel">
            <form method="GET" action="{{ route('admin.users.index') }}" class="search">
                <input type="search" name="q" value="{{ $search }}" placeholder="{{ __('Search by name or email') }}" aria-label="{{ __('Search users') }}" maxlength="150">
                <button class="btn btn-sm" type="submit">{{ __('Search') }}</button>
            </form>

            <div class="table-wrap top-space">
                <table>
                    <thead>
                        <tr>
                            <th>{{ __('User') }}</th>
                            <th>{{ __('Role') }}</th>
                            <th>{{ __('Status') }}</th>
                            <th>{{ __('Scans') }}</th>
                            <th>{{ __('Actions') }}</th>
                        </tr>
                    </thead>
                    <tbody>
                    @forelse($users as $user)
                        <tr>
                            <td>
                                <strong>{{ $user->name }}</strong>
                                <div class="small">{{ $user->email }}</div>
                            </td>
                            <td>
                                @if($user->is_admin)
                                    <span class="badge">{{ __('Admin') }}</span>
                                @else
                                    {{ __('Member') }}
                                @endif
                            </td>
                            <td>
                                <span class="badge {{ $user->is_active ? '' : 'orange' }}">
                                    {{ __($user->is_active ? 'Active' : 'Blocked') }}
                                </span>
                            </td>
                            <td>{{ $user->predictions_count }}</td>
                            <td>
                                @if($user->is_admin)
                                    <span class="small">{{ __('Protected admin') }}</span>
                                @else
                                    <div class="actions">
                                        <form method="POST" action="{{ route('admin.users.status', $user) }}"
                                              onsubmit="return confirm('{{ __('Change this user account status?') }}')">
                                            @csrf
                                            @method('PATCH')
                                            <input type="hidden" name="is_active" value="{{ $user->is_active ? '0' : '1' }}">
                                            <button class="btn btn-sm secondary" type="submit">
                                                {{ __($user->is_active ? 'Block' : 'Unblock') }}
                                            </button>
                                        </form>
                                        <details>
                                            <summary class="btn btn-sm btn-danger-outline">{{ __('Delete') }}</summary>
                                            <p class="small">{{ __('Permanent deletion also removes this user\'s scans, feedback, notifications and uploaded images.') }}</p>
                                            <form method="POST" action="{{ route('admin.users.destroy', $user) }}"
                                                  onsubmit="return confirm('{{ __('Permanently delete this user and their data? This cannot be undone.') }}')">
                                                @csrf
                                                @method('DELETE')
                                                <label>
                                                    {{ __('Type :email to confirm', ['email' => $user->email]) }}
                                                    <input type="email" name="confirm_email" required autocomplete="off" placeholder="{{ __('Exact email address') }}">
                                                </label>
                                                <button type="submit" class="btn btn-sm btn-danger">{{ __('Delete permanently') }}</button>
                                            </form>
                                        </details>
                                    </div>
                                @endif
                            </td>
                        </tr>
                    @empty
                        <tr><td colspan="5">{{ __('No matching users found.') }}</td></tr>
                    @endforelse
                    </tbody>
                </table>
            </div>
            <div class="top-space">{{ $users->links() }}</div>
        </div>
    </div>
</section>
@endsection
