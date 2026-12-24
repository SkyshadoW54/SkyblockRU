package skyrubench.mixin;

import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Отметка каждого кадра — на входе в отрисовку. */
@Mixin(Minecraft.class)
public class FrameMixin {
	@Inject(method = "renderFrame", at = @At("HEAD"))
	private void bench$frame(boolean advance, CallbackInfo info) {
		skyrubench.Bench.frame((Minecraft) (Object) this);
	}
}
