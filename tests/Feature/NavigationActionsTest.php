<?php

namespace Tests\Feature;

use App\Models\Disease;
use App\Models\Prediction;
use App\Models\User;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\TestCase;

class NavigationActionsTest extends TestCase
{
    use RefreshDatabase;

    public function test_user_history_displays_view_and_delete_buttons_with_dashboard_back_link(): void
    {
        $user = User::factory()->create();
        $prediction = Prediction::create([
            'user_id' => $user->id,
            'image_path' => 'leaf-scans/test.jpg',
            'predicted_class' => 'Tomato___healthy',
            'confidence' => 0.7,
            'status' => 'completed',
        ]);

        $this->actingAs($user)->get('/history')
            ->assertOk()
            ->assertSee('Back to dashboard')
            ->assertSee('btn-danger', false)
            ->assertSee(route('predictions.show', $prediction));
    }

    public function test_admin_navigation_can_reach_users_diseases_predictions_and_details(): void
    {
        $admin = User::factory()->create(['is_admin' => true]);
        $member = User::factory()->create();
        $prediction = Prediction::create([
            'user_id' => $member->id,
            'image_path' => 'leaf-scans/test.jpg',
            'predicted_class' => 'Tomato___healthy',
            'confidence' => 0.7,
            'status' => 'completed',
        ]);

        $this->actingAs($admin)->get('/admin')
            ->assertOk()
            ->assertSee(route('admin.users.index'))
            ->assertSee(route('admin.diseases.index'))
            ->assertSee(route('admin.predictions.index'));

        $this->get('/admin/users')->assertOk()->assertSee('Back to admin');
        $this->get('/admin/diseases')->assertOk()->assertSee('Back to admin');
        $this->get('/admin/diseases/create')->assertOk()->assertSee('Back to diseases');
        $this->get('/admin/predictions')->assertOk()
            ->assertSee(route('predictions.show', $prediction));

        $this->get(route('predictions.show', $prediction))
            ->assertOk()
            ->assertSee('Back to predictions')
            ->assertDontSee('Save feedback');
    }

    public function test_member_cannot_access_admin_screens(): void
    {
        $member = User::factory()->create(['is_admin' => false]);
        $this->actingAs($member)->get('/admin/users')->assertForbidden();
        $this->get('/admin/diseases')->assertForbidden();
        $this->get('/admin/predictions')->assertForbidden();
    }
}
