@extends('layouts.app')
@section('title','Admin Dashboard')
@section('content')
<section class="section">
    <div class="container">
        <div class="page-head">
            <div><h1>{{ __('Admin Dashboard') }}</h1></div>
            <div class="page-actions">
                <x-back-link :href="route('dashboard')" :label="__('Back to dashboard')" />
                <a class="btn secondary" href="{{ route('admin.users.index') }}">{{ __('Manage users') }}</a>
                <a class="btn secondary" href="{{ route('admin.diseases.index') }}">{{ __('Manage Diseases') }}</a>
                <a class="btn secondary" href="{{ route('admin.predictions.index') }}">{{ __('All predictions') }}</a>
                <a class="btn secondary" href="{{ route('admin.evaluation') }}">{{ __('Model Evaluation') }}</a>
            </div>
        </div>

        <div class="stats admin-stats">
            <div class="stat"><span>{{ __('Users') }}</span><strong>{{ $users }}</strong></div>
            <div class="stat"><span>{{ __('Total predictions') }}</span><strong>{{ $predictions }}</strong></div>
            <div class="stat"><span>{{ __('Completed') }}</span><strong>{{ $completedPredictions }}</strong></div>
            <div class="stat"><span>{{ __('Pending') }}</span><strong>{{ $pendingPredictions }}</strong></div>
            <div class="stat"><span>{{ __('Failed') }}</span><strong>{{ $failedPredictions }}</strong></div>
            <div class="stat"><span>{{ __('Active classes') }}</span><strong>{{ $diseases }}</strong></div>
            <div class="stat"><span>{{ __('Avg confidence') }}</span><strong>{{ $scoredPredictions ? $avgConfidence.'%' : '—' }}</strong></div>
        </div>

        <div class="panel">
            <h2>{{ __('Confidence distribution') }}</h2>
            @foreach([['High', $highConfidencePredictions, 'high'], ['Moderate', $moderateConfidencePredictions, 'moderate'], ['Low', $lowConfidencePredictions, 'low']] as [$label, $count, $band])
                @php($percentage = $scoredPredictions ? 100 * $count / $scoredPredictions : 0)
                <div class="analytics-row"><span>{{ __($label) }}</span><progress class="analytics-bar {{ $band }}" value="{{ $percentage }}" max="100" aria-label="{{ __($label) }}"></progress><strong>{{ $count }} · {{ number_format($percentage, 1) }}%</strong></div>
            @endforeach
            <p class="small">{{ __('Confidence is not model accuracy.') }} · {{ __('Result inconclusive') }}: {{ $inconclusivePredictions }}</p>
        </div>

        <div class="panel top-space">
            <h2>{{ __('User feedback') }}</h2>
            <p>{{ __('Looks correct:') }} <strong>{{ $correctFeedback }}</strong> · {{ __('Looks incorrect:') }} <strong>{{ $incorrectFeedback }}</strong></p>
        </div>

        <div class="panel top-space">
            <h2>{{ __('Latest predictions') }}</h2>
            @forelse($recent as $p)
                <div class="history-row">
                    <div>
                        <strong>{{ $p->user->email }} — {{ $p->isCompleted() ? \App\Support\LocalizedDisease::name($p->disease, $p->predicted_class) : $p->statusLabel() }}</strong>
                        <span>{{ $p->created_at->format('d M Y H:i') }} · {{ $p->statusLabel() }}</span>
                    </div>
                    <div class="row-trailing"><b>{{ $p->isCompleted() && !$p->isInconclusive() ? number_format($p->confidence*100,1).'%' : '—' }}</b><a class="btn btn-sm secondary" href="{{ route('predictions.show',$p) }}">{{ __('View result') }}</a></div>
                </div>
            @empty
                <p>{{ __('No predictions yet.') }}</p>
            @endforelse
        </div>
    </div>
</section>
@endsection
