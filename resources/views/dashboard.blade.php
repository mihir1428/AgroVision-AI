@extends('layouts.app')
@section('title', __('Dashboard'))
@section('content')
<section class="section">
    <div class="container">
        <div class="page-head">
            <div>
                <span class="eyebrow">{{ __('YOUR WORKSPACE') }}</span>
                <h1>{{ __('Hello, :name', ['name' => auth()->user()->name]) }}</h1>
                <p>{{ __('Upload a leaf photo or review your previous AI screenings.') }}</p>
            </div>
            <a class="btn" href="{{ route('predictions.create') }}">{{ __('+ New scan') }}</a>
        </div>

        <div class="stats">
            <div class="stat"><span>{{ __('Total scans') }}</span><strong>{{ $totalScans }}</strong></div>
            <div class="stat"><span>{{ __('Completed') }}</span><strong>{{ $completedScans }}</strong></div>
            <div class="stat"><span>{{ __('Average confidence') }}</span><strong>{{ $avgConfidence }}%</strong></div>
            <div class="stat"><span>{{ __('Supported classes') }}</span><strong>18</strong></div>
        </div>

        <div class="panel">
            <div class="panel-head"><h2>{{ __('Recent scans') }}</h2><a class="btn btn-sm secondary" href="{{ route('predictions.index') }}">{{ __('View all') }}</a></div>
            @forelse($recent as $item)
                <div class="history-row history-row-actions">
                    <div>
                        <strong>
                            @if($item->isCompleted())
                                {{ \App\Support\LocalizedDisease::name($item->disease, $item->predicted_class) }}
                            @elseif($item->isFailed())
                                {{ __('Analysis failed') }}
                            @else
                                {{ __('Analysis :status', ['status' => __($item->status)]) }}
                            @endif
                        </strong>
                        <span>{{ $item->created_at->format('d M Y, h:i A') }} · {{ $item->statusLabel() }}</span>
                    </div>
                    <div class="row-trailing"><b>{{ $item->isCompleted() ? number_format($item->confidence*100,1).'%' : '—' }}</b><a class="btn btn-sm secondary" href="{{ route('predictions.show',$item) }}">{{ __('View result') }}</a></div>
                </div>
            @empty
                <p>{{ __('No scans yet. Upload your first leaf image.') }}</p>
            @endforelse
        </div>
    </div>
</section>
@endsection
