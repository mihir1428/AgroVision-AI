<?php

namespace Tests\Feature;

use App\Models\Prediction;
use App\Models\User;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\TestCase;

class ProfessionalUiTest extends TestCase
{
    use RefreshDatabase;

    public function test_home_displays_brand_logo(): void
    {
        $this->get('/')->assertOk()->assertSee('/images/agrovision-logo.svg', false);
    }

    public function test_evaluation_requires_admin(): void
    {
        $member = User::factory()->create(['is_admin' => false]);
        $this->actingAs($member)->get('/admin/evaluation')->assertForbidden();
        $admin = User::factory()->create(['is_admin' => true]);
        $this->actingAs($admin)->get('/admin/evaluation')->assertOk()->assertSee('Model Evaluation');
    }

    public function test_history_filters_do_not_expose_other_users_scans(): void
    {
        $user = User::factory()->create();
        $other = User::factory()->create();
        $own = Prediction::create(['user_id'=>$user->id,'image_path'=>'leaf-scans/own.jpg','predicted_class'=>'Tomato___healthy','confidence'=>0.9,'status'=>'completed']);
        $foreign = Prediction::create(['user_id'=>$other->id,'image_path'=>'leaf-scans/other.jpg','predicted_class'=>'Tomato___healthy','confidence'=>0.9,'status'=>'completed']);
        $this->actingAs($user)->get('/history?q=Tomato&status=completed')->assertOk()
            ->assertSee(route('predictions.show', $own))
            ->assertDontSee(route('predictions.show', $foreign));
    }
}
