@extends('layouts.app')
@section('title', __('Model Evaluation'))
@section('content')
<section class="section"><div class="container">
<div class="page-head"><h1>{{ __('Model Evaluation') }}</h1><x-back-link :href="route('admin.dashboard')" :label="__('Back to admin')" /></div>
<p class="small">{{ __('Recorded V2 TFLite crop-first test results; real-field generalization is not yet verified.') }}</p>
@if(is_array($metrics))
<div class="stats admin-stats">
@foreach(['accuracy'=>'Accuracy','precision_macro'=>'Macro precision','recall_macro'=>'Macro recall','f1_macro'=>'Macro F1-score','crop_accuracy'=>'Crop accuracy'] as $key=>$label)
<div class="stat"><span>{{ __($label) }}</span><strong>{{ isset($metrics[$key]) ? number_format($metrics[$key]*100,2).'%' : '—' }}</strong></div>
@endforeach
</div>
<div class="panel"><h2>{{ __('Test dataset') }}</h2><p>{{ __('Test images') }}: {{ $metrics['test_images'] ?? '—' }} · {{ __('Classes') }}: {{ $metrics['classes'] ?? '—' }}</p><p class="small">{{ __('These metrics do not measure unknown crop detection. Tomato early blight recall was 66%.') }}</p></div>
@else
<div class="notice">{{ __('Evaluation report unavailable.') }}</div>
@endif
</div></section>
@endsection