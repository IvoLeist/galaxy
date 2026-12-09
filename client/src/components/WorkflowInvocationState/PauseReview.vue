<script setup lang="ts">
import { BAlert } from "bootstrap-vue";
import { onBeforeUnmount, onMounted, ref } from "vue";

import { GalaxyApi } from "@/api";
import type { InvocationStep } from "@/api/invocations";
import { fetchPlugins } from "@/api/plugins";
import { errorMessageAsString } from "@/utils/simple-error";

import GButton from "@/components/BaseComponents/GButton.vue";
import GenericHistoryItem from "@/components/History/Content/GenericItem.vue";
import VisualizationFrame from "@/components/Visualizations/VisualizationFrame.vue";

const props = defineProps<{
    invocationId: string;
    stepId: string;
    input: NonNullable<InvocationStep["review_input"]>;
}>();

const emit = defineEmits<{ (e: "reviewed"): void }>();
const hasEditor = ref(false);
const editing = ref(false);
const submitting = ref(false);
const submitted = ref(false);
const errorMessage = ref("");

onMounted(async () => {
    if (props.input.src === "hda") {
        try {
            hasEditor.value = (await fetchPlugins(props.input.id)).some((plugin) => plugin.name === "aceeditor");
        } catch (error) {
            errorMessage.value = errorMessageAsString(error);
        }
    }
});

let observer: MutationObserver | undefined;

// Ace Editor 0.0.4 adds its Export button after loading the dataset. In this
// frame only, bind that button to the review API instead of a standalone export.
function bindReviewSave(doc: Document) {
    const win = doc.defaultView as (Window & { ace?: typeof import("ace-builds") }) | null;
    function bind() {
        const button = doc.querySelector<HTMLButtonElement>("#export-btn");
        const element = doc.getElementById("editor");
        if (!button || !element || !win?.ace) {
            return false;
        }
        const editor = win.ace.edit(element);
        button.textContent = "Save and resume workflow";
        button.onclick = async () => {
            button.disabled = true;
            editor.setReadOnly(true);
            await submit(true, editor.getValue());
            if (!submitted.value) {
                button.disabled = false;
                editor.setReadOnly(false);
            }
        };
        return true;
    }
    if (!bind()) {
        observer = new MutationObserver(() => {
            if (bind()) {
                observer?.disconnect();
            }
        });
        observer.observe(doc.body, { childList: true, subtree: true });
    }
}
onBeforeUnmount(() => observer?.disconnect());

async function submit(approve: boolean, content?: string) {
    if (submitting.value || submitted.value) {
        return;
    }
    submitting.value = true;
    errorMessage.value = "";
    try {
        const { error } = await GalaxyApi().PUT("/api/invocations/{invocation_id}/steps/{step_id}", {
            params: { path: { invocation_id: props.invocationId, step_id: props.stepId } },
            body: { action: approve, reviewed_content: content },
        });
        if (error) {
            throw error;
        }
        submitted.value = true;
        emit("reviewed");
    } catch (error) {
        errorMessage.value = errorMessageAsString(error);
    } finally {
        submitting.value = false;
    }
}
</script>

<template>
    <div class="my-2">
        <BAlert v-if="submitted" variant="success" show>Review submitted.</BAlert>
        <template v-else>
            <GenericHistoryItem :item-id="input.id" :item-src="input.src" />
            <GButton v-if="hasEditor && !editing" color="blue" @click="editing = true">Review in Ace Editor</GButton>
            <div v-if="editing" class="review-editor">
                <VisualizationFrame name="aceeditor" :config="{ dataset_id: input.id }" @load="bindReviewSave" />
            </div>
            <BAlert v-if="errorMessage" class="mt-2" variant="danger" show>{{ errorMessage }}</BAlert>
            <div class="mt-2">
                <GButton v-if="!editing" :disabled="submitting" @click="submit(true)">Approve original input</GButton>
                <GButton color="red" outline :disabled="submitting" @click="submit(false)"
                    >Reject and cancel workflow</GButton
                >
            </div>
        </template>
    </div>
</template>

<style scoped>
.review-editor {
    height: 24rem;
}
</style>
