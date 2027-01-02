import { mount, flushPromises } from "@vue/test-utils";
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { setActivePinia, createPinia } from 'pinia';
import { createI18n } from "vue-i18n";
import axios from 'axios';
import Home from '../Home.vue';
import LocationTable from '../home/LocationTable.vue';
import VueMultiselect from 'vue-multiselect';

vi.mock('../../data/photos.json', () => ({
  default: {
    2: { src: 'https://commons.test/fuji.jpg', page: 'https://commons.test/File:Fuji.jpg', author: 'Ansel', license: 'CC BY 4.0', license_url: 'https://cc.test/by/4.0' },
  },
}));
vi.mock('axios', () => ({ default: { get: vi.fn() } }));

// A fake Leaflet: records what Home asks the map to do.
const { map, markers } = vi.hoisted(() => ({ map: {}, markers: [] }));
vi.mock('leaflet.markercluster/dist/leaflet.markercluster', () => ({}));
vi.mock('leaflet', () => {
  class LatLng { constructor(lat, lng) { this.lat = lat; this.lng = lng; } }
  class Marker {
    constructor(latlng) { this.latlng = latlng; this.handlers = {}; }
    on(event, fn) { this.handlers[event] = fn; return this; }
    addTo() { return this; }
    bindPopup(content, options) { this.boundContent = content; this.popupOptions = options; return this; }
    openPopup() { return this; }
    setPopupContent(content) { this.popupContent = content; return this; }
  }
  class MarkerClusterGroup {
    constructor() { this.layers = []; }
    addLayer(layer) { this.layers.push(layer); }
  }
  return {
    default: {
      LatLng, Marker, MarkerClusterGroup,
      map: () => map,
      tileLayer: () => ({ addTo() {} }),
      marker: (latlng) => { const m = new Marker(latlng); markers.push(m); return m; },
      markerClusterGroup: () => new MarkerClusterGroup(),
    },
  };
});

const reef = { unique_number: 1, name: 'Great Barrier Reef', country: 'Australia', region: 'Asia', category: 'Natural', latitude: -18, longitude: 147 };
const fuji = { unique_number: 2, name: 'Fujisan', country: 'Japan', region: 'Asia', category: 'Cultural', latitude: 35, longitude: 138 };
const versailles = { unique_number: 3, name: 'Versailles', country: 'France', region: 'Europe', category: 'Cultural', latitude: 48, longitude: 2 };
const heritages = [reef, fuji, versailles];
const countries = [{ name: 'Australia', region: 'Asia' }, { name: 'Japan', region: 'Asia' }, { name: 'France', region: 'Europe' }];

const mountHome = async (pinia) => {
  const i18n = createI18n({
    legacy: false,
    locale: "en",
    fallbackLocale: "en",
    missingWarn: false,
    fallbackWarn: false,
    messages: { en: {} },
  });

  const wrapper = mount(Home, {
    props: { locale_params: 'en' },
    global: {
      plugins: [i18n, pinia],
      stubs: { 'el-input': true, 'el-table': true, 'el-table-column': true, 'el-pagination': true, VueMultiselect: true },
    },
  });
  await flushPromises();
  return wrapper;
};

// The map's current layers; eachLayer walks over them like Leaflet does.
let layers = [];

// Stands in for the browser's Image so tests decide when the popup image loads.
class FakeImage {
  static last;
  constructor() { FakeImage.last = this; }
}

const lastCenter = () => {
  const [latLng, zoom] = map.setView.mock.calls.at(-1);
  return [latLng.lat, latLng.lng, zoom];
};

describe("Home", () => {
  let wrapper;
  let pinia;

  beforeEach(async () => {
    layers = [];
    Object.assign(map, {
      setView: vi.fn(),
      eachLayer: vi.fn((fn) => [...layers].forEach(fn)),
      removeLayer: vi.fn((layer) => { layers = layers.filter(l => l !== layer); }),
      addLayer: vi.fn(),
    });
    markers.length = 0;
    vi.stubGlobal('Image', FakeImage);
    pinia = createPinia();
    setActivePinia(pinia);
    axios.get.mockResolvedValue({ data: { data: heritages, countries, regions: [{ name: 'Asia' }, { name: 'Europe' }] } });
    wrapper = await mountHome(pinia);
  });

  afterEach(() => {
    wrapper.unmount();
    vi.clearAllMocks();
    vi.unstubAllGlobals();
  });

  describe("on mount", () => {
    it("fetches heritages for the current locale", () => {
      expect(axios.get).toHaveBeenCalledWith('/api/v1/world_heritages?locale=en');
    });

    it("passes every heritage to LocationTable", () => {
      expect(wrapper.findComponent(LocationTable).props('location')).toEqual(heritages);
    });

    it("puts a marker for every heritage on the map", () => {
      const cluster = map.addLayer.mock.calls.at(-1)[0];
      expect(cluster.layers.map(m => m.latlng)).toEqual([[-18, 147], [35, 138], [48, 2]]);
    });

    it("shows category counts in the summary", () => {
      expect(wrapper.vm.total_count).toBe(3);
      expect(wrapper.vm.natural_heritage_count).toBe(1);
      expect(wrapper.vm.cultural_heritage_count).toBe(2);
      expect(wrapper.vm.mixed_heritage_count).toBe(0);
    });
  });

  describe("country and region filters", () => {
    it("filters by country and centers on its first heritage", async () => {
      await wrapper.setData({ country: { name: 'Japan' } });

      expect(wrapper.vm.filterHeritages).toEqual([fuji]);
      expect(lastCenter()).toEqual([35, 138, 2]);
    });

    it("filters by region and limits the country list to it", async () => {
      await wrapper.setData({ region: { name: 'Asia' } });

      expect(wrapper.vm.filterHeritages).toEqual([reef, fuji]);
      expect(wrapper.vm.filterCountries.map(c => c.name)).toEqual(['Australia', 'Japan']);
      expect(lastCenter()).toEqual([-18, 147, 2]);
    });

    it("filters by country within a region", async () => {
      await wrapper.setData({ region: { name: 'Asia' } });
      await wrapper.setData({ country: { name: 'Japan' } });

      expect(wrapper.vm.filterHeritages).toEqual([fuji]);
    });

    it("falls back to the region's heritages when the country is cleared", async () => {
      await wrapper.setData({ region: { name: 'Asia' } });
      await wrapper.setData({ country: { name: 'Japan' } });
      await wrapper.setData({ country: null });

      expect(wrapper.vm.filterHeritages).toEqual([reef, fuji]);
      expect(lastCenter()).toEqual([-18, 147, 2]);
    });

    it("shows everything and centers on [0, 0] when the only filter, country, is cleared", async () => {
      await wrapper.setData({ country: { name: 'Japan' } });
      await wrapper.setData({ country: null });

      expect(wrapper.vm.filterHeritages).toEqual(heritages);
      expect(lastCenter()).toEqual([0, 0, 2]);
    });

    it("clears the country when the region changes", async () => {
      await wrapper.setData({ country: { name: 'France' } });
      await wrapper.setData({ region: { name: 'Asia' } });

      expect(wrapper.vm.country).toBeNull();
      expect(wrapper.vm.filterHeritages).toEqual([reef, fuji]);
    });

    it("shows everything and centers on [0, 0] when filters are cleared", async () => {
      await wrapper.setData({ region: { name: 'Europe' } });
      await wrapper.setData({ region: null });

      expect(wrapper.vm.filterHeritages).toEqual(heritages);
      expect(wrapper.vm.filterCountries).toEqual(countries);
      expect(lastCenter()).toEqual([0, 0, 2]);
    });
  });

  describe("table and marker interaction", () => {
    it("zooms to a heritage when its row is opened", () => {
      wrapper.vm.zoomToLocation(versailles);

      expect(lastCenter()).toEqual([48, 2, 10]);
    });

    it("restores the region filter when the zoomed-in marker's popup closes", async () => {
      await wrapper.setData({ region: { name: 'Asia' } });
      wrapper.vm.heritageDataFilter(fuji);
      wrapper.vm.zoomToLocation(fuji);

      markers.at(-1).handlers.popupclose();

      expect(wrapper.vm.filterHeritages).toEqual([reef, fuji]);
      expect(wrapper.vm.openRow).toBe(false);
    });

    it("keeps the picked country when it changes while a row's popup is open", async () => {
      // Picking a country swaps the markers; removing the open one fires popupclose.
      map.removeLayer.mockImplementation((layer) => {
        layers = layers.filter(l => l !== layer);
        layer.handlers?.popupclose?.();
      });
      map.addLayer.mockImplementation((layer) => { layers.push(layer); });
      await wrapper.setData({ region: { name: 'Asia' } });
      wrapper.vm.zoomToLocation(reef);
      layers.push(markers.at(-1));

      await wrapper.setData({ country: { name: 'Japan' } });

      expect(wrapper.vm.filterHeritages).toEqual([fuji]);
      expect(wrapper.findComponent(LocationTable).props('location')).toEqual([fuji]);
      expect(wrapper.vm.openRow).toBe(false);
    });

    it("restores the country within the region when the popup closes", async () => {
      await wrapper.setData({ region: { name: 'Asia' } });
      await wrapper.setData({ country: { name: 'Japan' } });
      wrapper.vm.heritageDataFilter(fuji);

      wrapper.vm.clearHeritageDataFilter();

      expect(wrapper.vm.filterHeritages).toEqual([fuji]);
    });

    it("zooms back out to the filtered list when the row is closed", async () => {
      await wrapper.setData({ country: { name: 'Japan' } });
      wrapper.vm.zoomToLocation(null);

      expect(lastCenter()).toEqual([35, 138, 2]);
    });

    it("narrows the table to a clicked marker's heritages and restores the filter on popup close", async () => {
      await wrapper.setData({ region: { name: 'Asia' } });
      const fujiMarker = markers.filter(m => m.latlng[0] === 35).at(-1);

      fujiMarker.handlers.click();
      expect(wrapper.vm.filterHeritages).toEqual([fuji]);
      expect(wrapper.vm.openRow).toBe(true);

      fujiMarker.handlers.popupclose();
      expect(wrapper.vm.filterHeritages).toEqual([reef, fuji]);
      expect(wrapper.vm.openRow).toBe(false);
    });

    it("updates the summary counts to match the table search", () => {
      wrapper.findComponent(LocationTable).vm.$emit('search-change', [versailles]);

      expect(wrapper.vm.total_count).toBe(1);
      expect(wrapper.vm.cultural_heritage_count).toBe(1);
      expect(wrapper.vm.natural_heritage_count).toBe(0);
    });
  });
  describe("clearing old markers", () => {
    let L;
    beforeEach(async () => { L = (await import('leaflet')).default; });

    it("removes markers and clusters but keeps other layers when the filter changes", async () => {
      const cluster = new L.MarkerClusterGroup();
      const marker = new L.Marker([0, 0]);
      const tiles = { tiles: true };
      layers = [cluster, marker, tiles];

      await wrapper.setData({ country: { name: 'Japan' } });

      expect(map.removeLayer).toHaveBeenCalledWith(cluster);
      expect(map.removeLayer).toHaveBeenCalledWith(marker);
      expect(map.removeLayer).not.toHaveBeenCalledWith(tiles);
      expect(layers).toEqual([tiles]);
    });

    it("keeps the marker filter while swapping markers to zoom in", () => {
      // Removing an open marker fires its popupclose handler.
      const openMarker = new L.Marker([35, 138]);
      openMarker.on('popupclose', () => wrapper.vm.clearHeritageDataFilter());
      layers = [openMarker];
      map.removeLayer.mockImplementation((layer) => layer.handlers.popupclose?.());
      wrapper.vm.heritageDataFilter(fuji);

      wrapper.vm.zoomToLocation(fuji);

      expect(map.removeLayer).toHaveBeenCalledWith(openMarker);
      expect(wrapper.vm.filterHeritages).toEqual([fuji]);
      expect(wrapper.vm.openRow).toBe(true);
    });
  });

  describe("marker popup", () => {
    const openPopup = () => {
      wrapper.vm.zoomToLocation(versailles);
      return markers.at(-1);
    };

    it("loads the heritage's photo and shows a loading message meanwhile", () => {
      const marker = openPopup();

      expect(FakeImage.last.src).toBe('https://myfistbucket20200429.s3.ap-northeast-1.amazonaws.com/world_heritages/3.jpg');
      expect(marker.boundContent.textContent).toBe('Loading image...');
    });

    it("replaces the loading message with the photo and name once loaded", () => {
      const marker = openPopup();

      FakeImage.last.onload();

      const content = marker.popupContent;
      expect(content.textContent).toBe('Versailles');
      expect(content.querySelector('img').getAttribute('src')).toBe(FakeImage.last.src);
    });

    it("shows every photo at the same size, whatever its source", () => {
      const sizes = [versailles, fuji].map((heritage) => {
        wrapper.vm.zoomToLocation(heritage);
        FakeImage.last.onload();
        const { width, height, objectFit } = markers.at(-1).popupContent.querySelector('img').style;
        return [width, height, objectFit];
      });

      expect(sizes).toEqual([['300px', '225px', 'cover'], ['300px', '225px', 'cover']]);
    });

    it("keeps the popup away from the summary panel above the map", () => {
      expect(openPopup().popupOptions.autoPanPaddingTopLeft).toEqual([20, 50]);
    });

    it("credits a Wikimedia Commons photo", () => {
      wrapper.vm.zoomToLocation(fuji);
      expect(FakeImage.last.src).toBe('https://commons.test/fuji.jpg');

      FakeImage.last.onload();

      const credit = markers.at(-1).popupContent.querySelector('small');
      expect(credit.textContent).toBe('photo: Ansel, CC BY 4.0, Wikimedia Commons');
      expect([...credit.querySelectorAll('a')].map(a => a.href)).toEqual(['https://cc.test/by/4.0', 'https://commons.test/File:Fuji.jpg']);
    });

    it("still shows the name when there is no photo", () => {
      const marker = openPopup();

      FakeImage.last.onerror();

      expect([...marker.boundContent.children].map(p => p.textContent)).toEqual(['Versailles', 'no_photo']);
    });

    it("restores the country filter when the popup closes", async () => {
      await wrapper.setData({ country: { name: 'Australia' } });
      wrapper.vm.heritageDataFilter(reef);

      markers.at(-1).handlers.popupclose();

      expect(wrapper.vm.filterHeritages).toEqual([reef]);
      expect(wrapper.vm.openRow).toBe(false);
    });

    it("shows everything again on popup close when no filter is set", () => {
      wrapper.vm.heritageDataFilter(reef);

      wrapper.vm.clearHeritageDataFilter();

      expect(wrapper.vm.filterHeritages).toEqual(heritages);
    });
  });

  describe("page controls", () => {
    it("filters when a region is picked in the dropdown", async () => {
      const [regionSelect] = wrapper.findAllComponents(VueMultiselect);

      await regionSelect.vm.$emit('update:modelValue', { name: 'Europe' });

      expect(wrapper.vm.region).toEqual({ name: 'Europe' });
      expect(wrapper.vm.filterHeritages).toEqual([versailles]);
    });

    it("filters when a country is picked in the dropdown", async () => {
      const [, countrySelect] = wrapper.findAllComponents(VueMultiselect);

      await countrySelect.vm.$emit('update:modelValue', { name: 'Australia' });

      expect(wrapper.vm.filterHeritages).toEqual([reef]);
    });

    it("hides and shows the summary when the toggle is clicked", async () => {
      const toggle = wrapper.find('.summary-toggle');
      expect(toggle.find('.toggle-hint').text()).toBe('hide_summary');

      await toggle.trigger('click');
      expect(wrapper.vm.showSummary).toBe(false);
      expect(toggle.find('.toggle-hint').text()).toBe('show_summary');

      await toggle.trigger('click');
      expect(wrapper.vm.showSummary).toBe(true);
    });
  });
});
