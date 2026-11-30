@extends('layouts.app')
@section('title', __('Scan History'))
@section('content')
<section class="section">
    <div class="container">
        <div class="page-head">
            <div><h1>{{ __('Scan History') }}</h1></div>
            <div class="page-actions"><x-back-link :href="route('dashboard')" :label="__('Back to dashboard')" /><a class="btn" href="{{ route('predictions.create') }}">{{ __('New scan') }}</a></div>
        </div>

        <form class="panel history-filters" method="GET" action="{{ route('predictions.index') }}">
            <label>{{ __('Search scans') }}<input type="search" name="q" value="{{ request('q') }}" maxlength="150" placeholder="{{ __('Search crop or disease') }}"></label>
            <label>{{ __('Status') }}<select name="status"><option value="">{{ __('All statuses') }}</option>
                @foreach(['queued','processing','completed','failed'] as $status)
                    <option value="{{ $status }}" @selected(request('status') === $status)>{{ __(ucfirst($status)) }}</option>
                @endforeach
            </select></label>
            <button class="btn" type="submit">{{ __('Search') }}</button>
            <a class="btn secondary" href="{{ route('predictions.index') }}">{{ __('Reset') }}</a>
        </form>
        <div class="panel table-wrap top-space">
            <table>
                <thead><tr><th>{{ __('Date') }}</th><th>{{ __('Result') }}</th><th>{{ __('Status') }}</th><th>{{ __('Confidence') }}</th><th></th></tr></thead>
                <tbody>
                @forelse($predictions as $p)
                    <tr>
                        <td>{{ $p->created_at->format('d M Y H:i') }}</td>
                        <td>
                            @if($p->isCompleted())
                                {{ \App\Support\LocalizedDisease::name($p->disease, $p->predicted_class) }}
                            @elseif($p->isFailed())
                                {{ __('Analysis failed') }}
                            @else
                                {{ __('Waiting for AI result') }}
                            @endif
                        </td>
                        <td><span class="badge status-{{ $p->status }}">{{ $p->statusLabel() }}</span> @if($p->is_demo)<span class="badge orange">{{ __('Demo') }}</span>@endif</td>
                        <td>{{ $p->isCompleted() && !$p->isInconclusive() ? number_format($p->confidence*100,1).'%' : '—' }}</td>
                        
                        <td class="actions-cell"><div class="table-actions">
                            <a class="btn btn-sm secondary" href="{{ route('predictions.show',$p) }}">{{ __('View result') }}</a>
                            <form method="POST" action="{{ route('predictions.destroy',$p) }}" onsubmit="return confirm('{{ __('Delete this scan?') }}')">
                                @csrf @method('DELETE')
                                <button type="submit" class="btn btn-sm btn-danger">{{ __('Delete') }}</button>
                            </form>
                        </div></td>
                    </tr>
                @empty
                    <tr><td colspan="5">{{ __('No scans found.') }}</td></tr>
                @endforelse
                </tbody>
            </table>
            {{ $predictions->links() }}
        </div>
    </div>
</section>
@endsection
