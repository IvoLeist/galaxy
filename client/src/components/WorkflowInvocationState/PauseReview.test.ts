import { shallowMount } from "@vue/test-utils";
import flushPromises from "flush-promises";
import { expect, it, vi } from "vitest";

import PauseReview from "./PauseReview.vue";
import GButton from "@/components/BaseComponents/GButton.vue";
import VisualizationFrame from "@/components/Visualizations/VisualizationFrame.vue";

const { update } = vi.hoisted(() => ({ update: vi.fn() }));
vi.mock("@/api", () => ({ GalaxyApi: () => ({ PUT: update }) }));
vi.mock("@/api/plugins", () => ({ fetchPlugins: async () => [{ name: "aceeditor" }] }));
vi.mock("@/components/History/Content/GenericItem.vue", () => ({
    default: { name: "GenericHistoryItem", render: () => null },
}));

it("saves Ace edits directly to the paused step and keeps the editor open for retry on failure", async () => {
    const wrapper = shallowMount(PauseReview as object, {
        propsData: { invocationId: "invocation", stepId: "pause", input: { src: "hda", id: "original" } },
    });
    await flushPromises();
    wrapper.findComponent(GButton).vm.$emit("click");
    await wrapper.vm.$nextTick();
    const frame = wrapper.findComponent(VisualizationFrame);
    expect(frame.props()).toMatchObject({ name: "aceeditor", config: { dataset_id: "original" } });

    const iframe = document.createElement("iframe");
    document.body.appendChild(iframe);
    try {
        const doc = iframe.contentDocument!;
        const editor = { getValue: () => "corrected TextGrid", setReadOnly: vi.fn() };
        Object.assign(iframe.contentWindow!, { ace: { edit: () => editor } });
        frame.vm.$emit("load", doc);
        doc.body.innerHTML = '<div id="editor"></div><button id="export-btn">Export</button>';
        const save = doc.querySelector("button")!;
        await vi.waitFor(() => expect(save.textContent).toBe("Save and resume workflow"));
        update.mockResolvedValueOnce({ error: { err_msg: "Upload failed" } }).mockResolvedValueOnce({});
        save.click();
        await flushPromises();
        expect(wrapper.text()).toContain("Upload failed");
        expect(wrapper.emitted("reviewed")).toBeUndefined();
        expect(save.disabled).toBe(false);
        save.click();
        await flushPromises();
        expect(update).toHaveBeenLastCalledWith("/api/invocations/{invocation_id}/steps/{step_id}", {
            params: { path: { invocation_id: "invocation", step_id: "pause" } },
            body: { action: true, reviewed_content: "corrected TextGrid" },
        });
        expect(wrapper.emitted("reviewed")).toHaveLength(1);
    } finally {
        iframe.remove();
        wrapper.destroy();
    }
});
