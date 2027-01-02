<template>
  <!-- <div class="page"> -->

  <!-- <div>
    <h1>{{ $t("greeting") }}</h1>
    <button @click="changeLanguage('en')">切換成英文</button>&nbsp;
    <button @click="changeLanguage('zh-TW')">切換成中文</button>
  </div> -->
  <div class="row">
    <div class="col-md-4">
      <div class="select">
        <div class="row">
          <div class="col">
            <VueMultiselect v-model="region" :options="regions" :allow-empty="true" label="name" track-by="name" :placeholder="$t('select_region')"></VueMultiselect>
          </div>
          <div class="col">
            <VueMultiselect v-model="country" :options="filterCountries" :allow-empty="true" label="name" track-by="name" :placeholder="$t('select_country')"></VueMultiselect>
          </div>
        </div>
        <LocationTable :location="filterHeritages" :openrow="openRow" @zoom-to-location="zoomToLocation" @search-change="onSearchChange"></LocationTable>
      </div>
    </div>
    <div class="col-md-8">
      <div class="summary-panel">
        <div class="row" v-show="showSummary">
          <div class="col summary-block"><h4>{{ $t('total') }}</h4><div class="total-block">{{ total_count }}</div></div>
          <div class="col summary-block"><h4>{{ $t('natural') }}</h4><div class="natural-heritages-block">{{ natural_heritage_count }}</div></div>
          <div class="col summary-block"><h4>{{ $t('cultural') }}</h4><div class="total-block">{{ cultural_heritage_count }}</div></div>
          <div class="col summary-block"><h4>{{ $t('mixed') }}</h4><div class="total-block">{{ mixed_heritage_count }}</div></div>
        </div>
        <div class="row summary-toggle" @click="showSummary = !showSummary">
          <div class="col-12 text-center p-0">
            <small class="toggle-hint">{{ showSummary ? $t('hide_summary') : $t('show_summary') }}</small>
            <span :style="{ display:'inline-block', transition:'transform 0.2s', transform: showSummary ? 'rotate(0deg)' : 'rotate(-90deg)' }">&#9660;</span>
          </div>
        </div>
      </div>
      <div class="row">
        <div id="map"></div>
      </div>
    </div>
  </div>
  <!-- </div> -->
</template>
<script>
import L from 'leaflet';
// import 'leaflet.markercluster';
import "leaflet.markercluster/dist/leaflet.markercluster";
// import "leaflet.markercluster/dist/markercluster.css";
// import "leaflet.markercluster/dist/MarkerCluster.Default.css";
import VueMultiselect from 'vue-multiselect'
import LocationTable from './home/LocationTable.vue';
import { mapState, mapActions } from 'pinia';
import { useStore } from '../store/main';
import photos from '../data/photos.json';
import { filterByLocation, countriesInRegion, heritagesAt, categoryCounts, mapCenter } from '../utils/heritageFilters';

let openStreetMap = {};

export default {
  components: { VueMultiselect, LocationTable },
  props: {
    locale_params: {
      type: String,
      required: true
    }
  },
  data() {
    return {
      country: null,
      region: null,
      filterCountries: [],
      filterHeritages: [],
      summaryHeritages: [],
      showSummary: true,
      openRow: false,
      Map: {},
    }
  },
  // ...
  computed: {
    ...mapState(useStore, ['heritages', 'countries', 'regions']),
    summaryCounts() {
      return categoryCounts(this.summaryHeritages.length ? this.summaryHeritages : this.heritages);
    },
    total_count() {
      return this.summaryCounts.total;
    },
    natural_heritage_count() {
      return this.summaryCounts.natural;
    },
    cultural_heritage_count() {
      return this.summaryCounts.cultural;
    },
    mixed_heritage_count() {
      return this.summaryCounts.mixed;
    },
  },
  methods: {
    ...mapActions(useStore, ['fetchData']),
    onSearchChange(list) {
      this.summaryHeritages = list;
    },
    // Removes every marker and marker cluster, leaving the tile layer.
    clearMarkers(map) {
      map.eachLayer((layer) => {
        if (layer instanceof L.MarkerClusterGroup || layer instanceof L.Marker) {
          map.removeLayer(layer);
        }
      });
    },
    updateMap(openStreetMap) {
      this.clearMarkers(openStreetMap);

      let markers = L.markerClusterGroup();
      this.filterHeritages.map((heritage) => {
        let marker = L.marker([
          heritage.latitude,
          heritage.longitude,
        ])

        marker.on('click', () => {
          this.setMarkerPopupContent(marker, heritage)
          this.heritageDataFilter(heritage)
        });
        marker.on('popupclose', () => {
          this.clearHeritageDataFilter();
        });
        return marker;
      }).forEach((item) => {
        markers.addLayer(item)
      });
      openStreetMap.addLayer(markers);
    },
    // nameWithLang ({ name, language }) {
    //   return `${name} — [${language}]`
    // }
    zoomToLocation(item) {
      if (item == null) {
        openStreetMap.setView(new L.LatLng(...mapCenter(this.filterHeritages)), 2);
        this.updateMap(openStreetMap);
      } else {
        // Removing the open marker fires popupclose; don't let that reset the filter.
        this._transitioning = true;
        this.clearMarkers(openStreetMap);
        this._transitioning = false;
        let marker = L.marker([
            item.latitude,
            item.longitude
          ])
        marker.addTo(openStreetMap);
        this.setMarkerPopupContent(marker, item);
        marker.on('popupclose', () => {
          this.clearHeritageDataFilter();
        });
        openStreetMap.setView(new L.LatLng(item.latitude, item.longitude), 10);
      }
    },
    setMarkerPopupContent(marker, heritage) {
      const popupContent = document.createElement('div');
      popupContent.style.width = '300px';
      // Every photo gets the same 4:3 box; what does not fit is cropped evenly.
      const imgElement = document.createElement('img');
      imgElement.style.cssText = 'display: block; width: 300px; height: 225px; object-fit: cover;';

      const loadingText = document.createElement('p');
      loadingText.textContent = "Loading image...";
      popupContent.appendChild(loadingText);

      const img = new Image();
      // Photos from Wikimedia Commons are credited; the others are on S3.
      const photo = photos[heritage.unique_number];
      img.src = photo ? photo.src : `https://myfistbucket20200429.s3.ap-northeast-1.amazonaws.com/world_heritages/${heritage.unique_number}.jpg`;

      img.onload = () => {
        // Replace loading text with the image once loaded
        popupContent.removeChild(loadingText);
        imgElement.src = img.src;

        const descElement = document.createElement('p');
        descElement.textContent = heritage.name;
        popupContent.appendChild(descElement);
        popupContent.appendChild(imgElement);
        if (photo) {
          popupContent.appendChild(this.photoCredit(photo));
        }

        marker.setPopupContent(popupContent).openPopup();
      };

      img.onerror = () => {
        // Newly added heritages have no photo yet: still say which one this is.
        loadingText.textContent = this.$t('no_photo');
        const nameElement = document.createElement('p');
        nameElement.textContent = heritage.name;
        popupContent.insertBefore(nameElement, loadingText);
      };
      // The top padding keeps the popup clear of the summary panel above the map.
      marker.bindPopup(popupContent, { maxWidth: "auto", autoPanPaddingTopLeft: [20, 50] }).openPopup();
    },
    // "Photo: <author>, <licence>, Wikimedia Commons", as the Commons licences require.
    photoCredit(photo) {
      const link = (text, href) => {
        const a = document.createElement('a');
        a.textContent = text;
        a.href = href;
        a.target = '_blank';
        a.rel = 'noopener';
        return a;
      };
      const credit = document.createElement('small');
      credit.style.display = 'block';
      credit.append(
        `${this.$t('photo')}: ${photo.author}, `,
        photo.license_url ? link(photo.license, photo.license_url) : photo.license,
        ', ',
        link('Wikimedia Commons', photo.page),
      );
      return credit;
    },
    heritageDataFilter(item) {
      this.filterHeritages = heritagesAt(this.heritages, item);
      this.openRow = true;
    },
    clearHeritageDataFilter() {
      if (this._transitioning) return;
      // Back to the dropdown filters (country within region), the same list the
      // country / region watchers show. Changing the country while a popup is
      // open removes that marker, which fires popupclose; using the region
      // alone here would overwrite the country the user just picked.
      this.filterHeritages = filterByLocation(this.heritages, { country: this.country, region: this.region });
      this.openRow = false;
    },
    // changeLanguage(newLocale) {
    //   this.$i18n.locale = newLocale;
    // },
  },
  watch: {
    country(value) {
      this.filterHeritages = filterByLocation(this.heritages, { country: value, region: this.region });
      const center = value || this.region ? mapCenter(this.filterHeritages) : [0, 0];
      openStreetMap.setView(new L.LatLng(...center), 2);
      this.updateMap(openStreetMap);
    },
    region(value) {
      this.filterHeritages = filterByLocation(this.heritages, { region: value });
      this.filterCountries = countriesInRegion(this.countries, value);
      this.country = null;
      openStreetMap.setView(new L.LatLng(...(value ? mapCenter(this.filterHeritages) : [0, 0])), 2);
      this.updateMap(openStreetMap);
    },
  },
  mounted() {
    openStreetMap = L.map('map', {
      center: [0, 0],
      zoom: 1,
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: 'Map data &copy; <a href="https://www.openstreetmap.org/">OpenStreetMap</a> contributors, <a href="https://creativecommons.org/licenses/by-sa/2.0/">CC-BY-SA</a>, Imagery © <a href="https://www.mapbox.com/">Mapbox</a>',
      maxZoom: 20,
    }).addTo(openStreetMap);

    console.log('mounted',this.locale_params)

    this.$i18n.locale = this.locale_params;

    this.fetchData(this.locale_params).then(() => {
      this.filterHeritages = this.heritages
      this.filterCountries = this.countries
      this.updateMap(openStreetMap)
    })
    console.log('test cd!')
    // axios.get('/api/v1/world_heritages').then((response) => {
      // console.log(response);
      // this.locations = response.data.data;
      // this.showLocations = response.data.data;
      // this.country_list = response.data.countries;
      // this.showCountryList = response.data.countries;
      // this.country = this.options[0];
      // this.updateMap(openStreetMap);
    // });
  },
};
</script>
<style src="vue-multiselect/dist/vue-multiselect.css"></style>
<style scoped lang="scss">
  // .page {
  //   display: flex;
  // }

  #map {
      // margin-top: 150px;
      // position: relative;
      height: 75vh;
      width: 100%;
  }
  .select {
    margin-top: 10px;
    margin-left: 10px;
    // margin-right: 10px;
    // width: 50%;
  }
  .summary-panel {
    position: relative;
    z-index: 10;
    box-shadow: 0 4px 8px rgba(0, 0, 0, 0.25);
  }
  .summary-toggle {
    cursor: pointer;
    background-color: lightgrey;
    line-height: 1.4;
  }
  .toggle-hint {
    display: block;
    color: #888;
    font-size: 0.7rem;
    margin-top: 2px;
  }
  .summary-block {
    text-align: center;
    font-size: 40px;
    padding-right: 0;
    padding-left: 0;
    h4 {
      margin-bottom: 0;
      padding-top: 10px;
      background-color: lightgrey;
    }
  }
  .total-block {
    text-align: center;
    line-height: 100px;
    background-color: lightgrey;
    vertical-align: middle;
  }
  .natural-heritages-block {
    text-align: center;
    line-height: 100px;
    background-color: lightgrey;
    vertical-align: middle;
  }
</style>
