<?php

namespace Tests\Feature;

use App\Models\Prediction;
use App\Models\User;
use App\Services\PlantDiseaseAiService;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Storage;
use Tests\TestCase;

class V52IntegrationTest extends TestCase
{
    use RefreshDatabase;

    private function reject(): array
    {
        return ['model_version'=>'agrovision-mobilenetv3-tflite-v5.2','is_demo'=>false,
            'experimental'=>true,'inconclusive'=>true,'reason'=>'uncertain_crop',
            'predicted_class'=>null,'confidence'=>null,'top_predictions'=>[],'crop_pipeline'=>null];
    }

    private function accepted(): array
    {
        return array_merge($this->reject(), [
            'inconclusive'=>false,'reason'=>null,'predicted_class'=>'Mango___healthy','confidence'=>.92,
            'top_predictions'=>[['class'=>'Mango___healthy','confidence'=>.92]],
            'crop_pipeline'=>['method'=>'independent_crop_disease_agreement','plant_class'=>'Mango',
                'plant_confidence'=>.98,'disease_confidence'=>.92,'independent_plant_model'=>true,
                'crop_predictions'=>[['crop'=>'Mango','confidence'=>.98]]],
        ]);
    }

    public function test_production_accepts_real_v52_response(): void
    {
        $this->app->instance('env','production');
        config(['services.ai.url'=>'https://agrovision-v51-staging.onrender.com/v52']);
        Http::fake(['*/v52/predict'=>Http::response($this->accepted())]);
        $result=app(PlantDiseaseAiService::class)->predict(UploadedFile::fake()->image('leaf.jpg',224,224));
        $this->assertSame('Mango___healthy',$result['predicted_class']);
        Http::assertSent(fn($request)=>$request->url()==='https://agrovision-v51-staging.onrender.com/v52/predict');
    }

    public function test_rejected_image_is_not_a_diagnosis_even_with_selected_crop(): void
    {
        Http::fake(['*/predict'=>Http::response($this->reject())]);
        $this->postJson('/api/predict',['selected_crop'=>'Mango','leaf_image'=>UploadedFile::fake()->image('leaf.jpg',224,224)])
            ->assertOk()->assertJsonPath('prediction.class','Inconclusive')
            ->assertJsonPath('prediction.inconclusive',true)->assertJsonPath('prediction.confidence',null)
            ->assertJsonPath('prediction.reason','uncertain_crop')->assertJsonPath('prediction.top_predictions',[])
            ->assertJsonPath('disease',null);
    }

    public function test_rejected_scan_is_completed_without_disease_or_score(): void
    {
        Storage::fake('public');
        config(['queue.default'=>'sync','services.realtime.enabled'=>false]);
        Http::fake(['*/predict'=>Http::response($this->reject())]);
        $user=User::factory()->create(['language'=>'en']);
        $this->actingAs($user)->post('/scan',['leaf_image'=>UploadedFile::fake()->image('leaf.jpg',224,224)])->assertRedirect();
        $p=Prediction::where('user_id',$user->id)->latest()->firstOrFail();
        $this->assertSame('completed',$p->status);
        $this->assertTrue($p->isInconclusive());
        $this->assertNull($p->disease_id);
        $this->get(route('predictions.show',$p))->assertOk()->assertSee('Result inconclusive')->assertDontSee('Selected crop and AI result disagree.')
            ->assertSee('The model could not identify the crop confidently.')
            ->assertSee('agrovision-mobilenetv3-tflite-v5.2')
            ->assertDontSee('Older scan:');
        $this->getJson(route('predictions.status',$p))->assertOk()->assertJsonPath('confidence',null);
    }

    public function test_malformed_rejection_fails_closed(): void
    {
        $this->app->instance('env','production');
        config(['services.ai.allow_demo_fallback'=>false]);
        Http::fake(['*/predict'=>Http::response(array_merge($this->reject(), ['confidence'=>.9]))]);
        $this->expectException(\RuntimeException::class);
        app(PlantDiseaseAiService::class)->predict(UploadedFile::fake()->image('leaf.jpg',224,224));
    }
}
