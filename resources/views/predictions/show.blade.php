@extends('layouts.app')

@section('title', __('Prediction Result'))

@section('content')
@php
    $isQueued = $prediction->isQueued();
    $isProcessing = $prediction->isProcessing();
    $isPending = $isQueued || $isProcessing;
    $isCompleted = $prediction->isCompleted();
    $inconclusive = $prediction->isInconclusive();
    $confirmation = data_get($prediction->raw_response, 'crop_confirmation', []);
    $rejectionMessage = match (data_get($prediction->raw_response, 'reason')) {
        'uncertain_crop' => 'The model could not identify the crop confidently.',
        'unsupported_or_unknown' => 'The model could not match the image to a supported crop.',
        'disabled_crop' => 'This crop is not enabled in the current model.',
        'model_disagreement' => 'The independent plant and disease models disagree.',
        'uncertain_disease' => 'The disease model could not identify a disease confidently.',
        'insufficient_image_detail' => 'The image has insufficient visual detail.',
        default => 'The model did not return a reliable diagnosis.',
    };
    $isFailed = $prediction->isFailed();
    $highThreshold = (float) config('services.ai.high_confidence', .85);
    $lowThreshold = (float) config('services.ai.low_confidence', .65);
    $ambiguityMargin = (float) config('services.ai.ambiguity_margin', .15);
    // New scans carry crop marginal and within-crop disease probabilities.
    // Legacy scans have only an incomplete global top-three list.
    $cropPipeline = data_get($prediction->raw_response, 'crop_pipeline');
    $isIndependent = is_array($cropPipeline) && ($cropPipeline['method'] ?? null) === 'independent_crop_disease_agreement';
    $isCropFirst = is_array($cropPipeline) && ($cropPipeline['method'] ?? null) === 'joint_class_probability_aggregation';
    $modelCrop = explode('___', (string) $prediction->predicted_class, 2)[0] ?? '';
    $rankedPredictions = collect($prediction->top_predictions ?? [])
        ->filter(fn ($candidate) => $modelCrop !== '' && str_starts_with((string) ($candidate['class'] ?? ''), $modelCrop . '___'))
        ->values();
    $cropNames = ['Tomato' => __('Tomato'), 'Potato' => __('Potato'), 'Corn' => __('Corn'), 'Pepper' => __('Bell Pepper'), 'Rice' => __('Rice'), 'Mango' => __('Mango'), 'Banana' => __('Banana')];
    $selectedPlant = $cropNames[$modelCrop] ?? $modelCrop;
    $plantConfidence = ($isCropFirst || $isIndependent) ? (float) ($cropPipeline['plant_confidence'] ?? 0) : null;
    $diseaseConfidence = ($isCropFirst || $isIndependent) ? (float) ($cropPipeline['disease_confidence'] ?? 0) : null;
    // Compare the scores actually displayed in the same-crop top predictions.
    $scoreField = $isCropFirst ? 'within_crop_confidence' : 'confidence';
    $topScore = $isCropFirst
        ? (float) data_get($rankedPredictions->get(0), $scoreField, 0)
        : (float) $prediction->confidence;
    $secondConfidence = (float) data_get($rankedPredictions->get(1), $scoreField, 0);
    $topGap = $isCompleted ? max(0, $topScore - $secondConfidence) : null;
    $isLowConfidence = $isCompleted && !$inconclusive && $prediction->confidence < $lowThreshold;
    $isModerateConfidence = $isCompleted && $prediction->confidence >= $lowThreshold && $prediction->confidence < $highThreshold;
    $hasCloseAlternative = $isCompleted && $rankedPredictions->count() > 1 && $topGap < $ambiguityMargin;
@endphp

<section class="section">
    <div class="container">
        <div class="page-head">
            <div>
                

                @if($isCompleted)
                    <h1>{{ ($isLowConfidence || $hasCloseAlternative) ? __('Possible match · ') : '' }}{{ \App\Support\LocalizedDisease::name($prediction->disease, $prediction->predicted_class) }}</h1>
                @elseif($isFailed)
                    <h1>{{ __('Analysis could not be completed') }}</h1>
                @else
                    <h1>{{ __($isProcessing ? 'Analyzing your leaf image' : 'Leaf image queued') }}</h1>
                @endif

                <p id="predictionStatusText">{{ $prediction->statusLabel() }}</p>
            </div>

            <div class="page-actions">
                @if(auth()->user()->is_admin && $prediction->user_id !== auth()->id())
                    <x-back-link :href="route('admin.predictions.index')" :label="__('Back to predictions')" />
                @else
                    <x-back-link :href="route('predictions.index')" :label="__('Back to history')" />
                @endif
                <a class="btn" href="{{ route('predictions.create') }}">{{ __('Scan another') }}</a>
            </div>
        </div>

        @if($prediction->is_demo)
            <div class="alert warning">
                <strong>{{ __('Development demo result:') }}</strong> {{ __('this prediction came from the deterministic fallback, not the trained CNN.') }}
                {{ __('Start the included AI service and set') }} <code>AI_ALLOW_DEMO_FALLBACK=false</code> {{ __('before evaluation or presentation.') }}
            </div>
        @endif

        @if($inconclusive)
            <div class="alert warning" role="alert">
                @if($prediction->predicted_class === \App\Support\PredictionSafety::MISMATCH)
                <strong>{{ __('Selected crop and AI result disagree.') }}</strong>
                <p>{{ __('Selected crop') }}: {{ __($cropNames[$prediction->selected_crop] ?? $prediction->selected_crop ?? 'Unknown') }} · {{ __('AI suggested crop') }}: {{ $cropNames[$confirmation['detected'] ?? ''] ?? __('Unknown') }}</p>
                @else
                <strong>{{ __('Result inconclusive — retake photo') }}</strong>
                <p>{{ __($rejectionMessage) }}</p>
                @endif
                <p>{{ __('No disease diagnosis is shown. Retake a photo of the whole leaf in natural light and verify the crop.') }}</p>
            </div>
        @elseif($isCompleted && $prediction->selected_crop)
            <div class="notice">{{ __('Selected crop') }}: {{ $cropNames[$prediction->selected_crop] ?? $prediction->selected_crop }} · {{ __('AI agrees with your selection; this is not independent confirmation.') }}</div>
        @elseif($isCompleted)
            <div class="notice">{{ __('Auto detection can misidentify even familiar crops. Verify the plant before acting.') }}</div>
        @endif

        @if($inconclusive && $prediction->model_version)
            <p class="small">{{ __('Model:') }} {{ $prediction->model_version }}</p>
        @endif

        @if($isLowConfidence)
            <div class="alert warning">
                <strong>{{ __('Low-confidence result.') }}</strong> {{ __('Possible match only. Retake a clear leaf photo and verify symptoms before acting.') }}
            </div>
        @elseif($isModerateConfidence)
            <div class="alert info">
                <strong>{{ __('Moderate-confidence result.') }}</strong> {{ __('Check visible symptoms and alternative predictions.') }}
            </div>
        @endif

        @if($hasCloseAlternative)
            <div class="alert warning">
                <strong>{{ __('Close alternative detected.') }}</strong> {{ __('The top two predictions are only :gap percentage points apart. Consider another image or expert confirmation if the visible symptoms are unclear.', ['gap' => number_format($topGap * 100, 1)]) }}
            </div>
        @endif

        @if($isFailed)
            <div class="alert error">
                <strong>{{ __('The AI service could not finish this analysis.') }}</strong>
                {{ __('The image is still saved, so you can retry without uploading it again.') }}
                @if(config('app.debug') && $prediction->failure_reason)
                    <div class="small top-space-sm"><code>{{ $prediction->failure_reason }}</code></div>
                @endif
            </div>
            @if($prediction->user_id === auth()->id())
                <form method="POST" action="{{ route('predictions.retry', $prediction) }}" class="retry-form">
                    @csrf
                    <button class="btn">{{ __('Retry analysis') }}</button>
                </form>
            @endif
        @endif

        @if($isCompleted && !$inconclusive)
            <section class="pipeline-summary" aria-label="{{ __('Crop-first analysis') }}">
                <div class="pipeline-step">
                    <span class="pipeline-stage">{{ __('Plant Identification') }}</span>
                    <h2>{{ $selectedPlant }}</h2>
                    @if($isCropFirst || $isIndependent)
                        <p>{{ __('Estimated plant probability') }}: <strong>{{ number_format($plantConfidence * 100, 1) }}%</strong></p>
                        
                    @else
                        <p>{{ __('Plant inferred from the original winning crop–disease class.') }}</p>
                    @endif
                </div>
                <div class="pipeline-arrow" aria-hidden="true">→</div>
                <div class="pipeline-step">
                    <span class="pipeline-stage">{{ __('Disease Detection') }}</span>
                    <h2>{{ \App\Support\LocalizedDisease::name($prediction->disease, $prediction->predicted_class) }}</h2>
                    @if($isIndependent)
                        <p>{{ __('Disease model score') }}: <strong>{{ number_format($diseaseConfidence * 100, 1) }}%</strong></p>
                    @elseif($isCropFirst)
                        <p>{{ __('Relative score within suggested crop') }}: <strong>{{ number_format($diseaseConfidence * 100, 1) }}%</strong></p>
                    @else
                        <p>{{ __('Only the original top-3 classes were saved for this older scan.') }}</p>
                    @endif
                </div>
            </section>
            <details class="model-details">
                <summary>{{ __('Model Details') }}</summary>
                <p>{{ $isIndependent ? __('Separate plant and disease models must agree. Scores are estimates, not a diagnosis.') : __('Plant and disease scores come from one joint model, not separate models. Scores are estimates, not a diagnosis.') }}</p>
                <p>{{ __('Model:') }} {{ $prediction->model_version ?: 'unknown' }}</p>
                @if(($isCropFirst || $isIndependent) && is_array($cropPipeline['crop_predictions'] ?? null))
                    <p>{{ __('Alternative crops') }}:
                        @foreach(array_slice($cropPipeline['crop_predictions'], 0, 3) as $cropScore)
                            {{ $cropNames[$cropScore['crop'] ?? ''] ?? __('Unknown') }} {{ number_format(($cropScore['confidence'] ?? 0) * 100, 1) }}%
                        @endforeach
                    </p>
                @endif
                @if($rankedPredictions->count() > 1)
                    <p>{{ __('Top-2 separation:') }} {{ number_format($topGap * 100, 1) }} {{ __('percentage points') }}</p>
                @endif
            </details>
        @endif

        <div class="result-grid">
            <div>
                <div class="image-card">
                    <img src="{{ Storage::url($prediction->image_path) }}" alt="Uploaded leaf">
                </div>

                <div class="panel top-space">
                    <h3>{{ __('Top predictions') }}{{ $inconclusive ? '' : ' — '.$selectedPlant }}</h3>
                    @if($isCompleted && !$inconclusive && !$isCropFirst && !$isIndependent)
                        <p class="small">{{ __('Older scan: these are only the saved alternatives for the winning plant; a complete same-plant ranking requires a new scan.') }}</p>
                    @endif

                    @if($inconclusive)
                        <p>{{ __($prediction->predicted_class === \App\Support\PredictionSafety::MISMATCH ? 'No disease ranking is shown when crops disagree.' : 'No disease ranking is shown for an uncertain result.') }}</p>
                    @elseif($isCompleted)
                        @forelse($rankedPredictions as $candidate)
                            <div class="score-row">
                                <span>{{ \App\Support\LocalizedDisease::name(null, $candidate['class'] ?? 'Unknown') }}</span>
                                <b>{{ number_format(($isCropFirst ? ($candidate['within_crop_confidence'] ?? 0) : ($candidate['confidence'] ?? 0)) * 100, 1) }}%</b>
                            </div>
                        @empty
                            <p>{{ __('No ranked alternatives were returned by the AI service.') }}</p>
                        @endforelse
                    @elseif($isFailed)
                        <p>{{ __('Top predictions are unavailable because the analysis failed.') }}</p>
                    @else
                        <div class="processing-row">
                            <span class="spinner" aria-hidden="true"></span>
                            <span>{{ $isProcessing ? 'The model is analyzing the image.' : 'Waiting for the queue worker.' }}</span>
                        </div>
                    @endif
                </div>
            </div>

            <div>
                <div class="confidence-card {{ $isPending ? 'processing-card' : '' }}">
                    @if($inconclusive)
                        <span>{{ __('Result inconclusive') }}</span><strong>—</strong>
                    @elseif($isCompleted)
                        <span>{{ __('Model Confidence') }}</span>
                        <strong>{{ number_format($prediction->confidence * 100, 1) }}%</strong>
                        <div class="bar"><i style="width: {{ min(100, $prediction->confidence * 100) }}%"></i></div>
                        <small>{{ __($prediction->confidence_label) }}</small>

                    @elseif($isFailed)
                        <span>{{ __('Prediction confidence') }}</span>
                        <strong>—</strong>
                        <small>{{ __('No confidence score is available for a failed analysis.') }}</small>
                    @else
                        <span>{{ __('AI pipeline status') }}</span>
                        <strong class="processing-word">{{ __($isProcessing ? 'Processing' : 'Queued') }}</strong>
                        <div class="bar indeterminate"><i></i></div>
                        <small>{{ __('The page will update automatically when the result is ready.') }}</small>
                    @endif
                </div>

                @if($isCompleted && $prediction->disease && !$inconclusive && !$hasCloseAlternative && !$isLowConfidence && !$prediction->is_demo)
                    <div class="panel top-space">
                        <h2>{{ __('Disease Information') }}</h2>

                        @if($prediction->disease->scientific_name)
                            <p class="scientific-name"><em>{{ $prediction->disease->scientific_name }}</em></p>
                        @endif

                        <h3>{{ __('Description') }}</h3>
                        <p>{{ \App\Support\LocalizedDisease::field($prediction->disease, 'description') }}</p>

                        <h3>{{ __('Common symptoms') }}</h3>
                        <p>{{ \App\Support\LocalizedDisease::field($prediction->disease, 'symptoms') }}</p>

                        <h3>{{ __('Likely cause') }}</h3>
                        <p>{{ \App\Support\LocalizedDisease::field($prediction->disease, 'cause') ?: __('Cause information is not available for this class.') }}</p>

                        <h3>{{ __('Prevention') }}</h3>
                        <p>{{ \App\Support\LocalizedDisease::field($prediction->disease, 'prevention') }}</p>

                        <h3>{{ __('Recommended actions') }}</h3>
                        <p>{{ \App\Support\LocalizedDisease::field($prediction->disease, 'management') }}</p>

                        <div class="notice">
                            {{ __('This is an AI-based preliminary screening result. It does not replace field inspection, laboratory diagnosis, or advice from a qualified agricultural professional.') }}
                        </div>
                    </div>
                @elseif($isCompleted && ($inconclusive || $hasCloseAlternative || $isLowConfidence || $prediction->is_demo))
                    <div class="notice">{{ __('Disease guidance is hidden for uncertain or demo results. Scan a supported crop again.') }}</div>
                @elseif($isCompleted)
                    <div class="alert warning top-space">
                        {{ __('No active knowledge-base record matches') }} <code>{{ $prediction->predicted_class }}</code>. {{ __('Ask an administrator to map this model class.') }}
                    </div>
                @elseif($isPending)
                    <div class="alert warning top-space" id="processingNotice">
                        {{ __($isProcessing ? 'AI analysis is currently processing.' : 'The scan is waiting in the processing queue.') }} {{ __('Please keep this page open; realtime updates and a polling fallback are active.') }}
                    </div>
                @endif

                @if($isCompleted && $prediction->user_id === auth()->id())
                    <div class="panel top-space">
                        <h3>{{ __('Does this result look correct?') }}</h3>
                        <form method="POST" action="{{ route('feedback.store', $prediction) }}">
                            @csrf
                            <div class="radio-row">
                                <label>
                                    <input type="radio" name="is_correct" value="1" {{ $prediction->feedback?->is_correct === true ? 'checked' : '' }}>
                                    {{ __('Looks correct') }}
                                </label>
                                <label>
                                    <input type="radio" name="is_correct" value="0" {{ $prediction->feedback && !$prediction->feedback->is_correct ? 'checked' : '' }}>
                                    {{ __('Looks incorrect') }}
                                </label>
                            </div>

                            <label>
                                {{ __('Optional comment') }}
                                <textarea name="comment" rows="3">{{ $prediction->feedback?->comment }}</textarea>
                            </label>

                            <button class="btn btn-sm">{{ __('Save feedback') }}</button>
                        </form>
                    </div>
                @endif
            </div>
        </div>
    </div>
</section>
@endsection

@if($isPending)
@push('scripts')
<script>
document.addEventListener('DOMContentLoaded', function () {
    const predictionId = @json($prediction->id);
    const statusUrl = @json(route('predictions.status', $prediction));
    let finished = false;
    let pollTimer = null;

    function finish() {
        if (finished) return;
        finished = true;
        if (pollTimer) clearInterval(pollTimer);
        window.location.reload();
    }

    function handleStatus(status) {
        if (status === 'completed' || status === 'failed') finish();
    }

    const socket = window.agrovisionSocket;
    if (socket) {
        const join = () => socket.emit('join-prediction', predictionId);
        if (socket.connected) join();
        socket.on('connect', join);
        socket.on('prediction-updated', function (data) {
            if (Number(data?.prediction_id) !== Number(predictionId)) return;
            handleStatus(data.status);
        });
    }

    async function pollStatus() {
        try {
            const response = await fetch(statusUrl, { headers: { 'Accept': 'application/json' } });
            if (!response.ok) return;
            const data = await response.json();
            handleStatus(data.status);

            const statusText = document.getElementById('predictionStatusText');
            if (statusText && data.status_label) statusText.textContent = data.status_label;
        } catch (error) {
            console.debug('Prediction status poll skipped.', error);
        }
    }

    pollTimer = setInterval(pollStatus, 4000);
    setTimeout(pollStatus, 1500);
});
</script>
@endpush
@endif
