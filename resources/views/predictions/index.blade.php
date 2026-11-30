@extends('layouts.app')
@section('title', __('Scan History'))
@section('content')
<section class="section">
    <div class="container">
        <div class="page-head">
            <div><span class="eyebrow">{{ __('SCAN HISTORY') }}</span><h1>{{ __('Your previous screenings') }}</h1></div>
            <a class="btn" href="{{ route('predictions.create') }}">{{ __('New scan') }}</a>
        </div>

        <div class="panel table-wrap">
            <table>
                <thead><tr><th>{{ __('Date') }}</th><th>{{ __('Result') }}</th><th>{{ __('Status') }}</th><th>{{ __('Confidence') }}</th><th>{{ __('Mode') }}</th><th></th></tr></thead>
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
                        <td><span class="badge status-{{ $p->status }}">{{ $p->statusLabel() }}</span></td>
                        <td>{{ $p->isCompleted() ? number_format($p->confidence*100,1).'%' : '—' }}</td>
                        <td>@if($p->is_demo)<span class="badge orange">{{ __('Demo') }}</span>@else<span class="badge">{{ __('AI') }}</span>@endif</td>
                        <td class="actions-cell">
                            <a href="{{ route('predictions.show',$p) }}">{{ __('Open') }}</a>
                            <form method="POST" action="{{ route('predictions.destroy',$p) }}" class="inline" onsubmit="return confirm('{{ __('Delete this scan?') }}')">
                                @csrf @method('DELETE')
                                <button class="link-button danger">{{ __('Delete') }}</button>
                            </form>
                        </td>
                    </tr>
                @empty
                    <tr><td colspan="6">{{ __('No scans found.') }}</td></tr>
                @endforelse
                </tbody>
            </table>
            {{ $predictions->links() }}
        </div>
    </div>
</section>
@endsection
