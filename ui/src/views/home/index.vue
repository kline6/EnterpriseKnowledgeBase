<template>
  <el-scrollbar class="home-scroll">
    <div class="home">
      <header class="home-hero">
        <h1 class="home-hero__title">{{ theme.themeInfo?.slogan || $t('theme.defaultSlogan') }}</h1>
        <img
          class="home-hero__art"
          src="@/assets/kline-reference/mountain-sun.svg"
          width="960"
          height="184"
          alt=""
          aria-hidden="true"
        />
      </header>

      <QuickCreate />
      <section class="home-resources">
        <h2 class="home-section-title">{{ $t('home.resource') }}</h2>
        <ResourceAggregation />
      </section>
      <StatisticsCharts />
      <Ranking />
    </div>
  </el-scrollbar>
</template>
<script setup lang="ts">
import StatisticsCharts from './component/StatisticsCharts.vue'
import QuickCreate from './component/QuickCreate.vue'
import ResourceAggregation from './component/ResourceAggregation.vue'
import Ranking from './component/Ranking.vue'
import useStore from '@/stores'

const { theme } = useStore()
</script>
<style lang="scss" scoped>
.home-scroll {
  background: var(--kline-admin-surface, #fff);
}
.home {
  --home-ink: var(--kline-admin-ink, #191715);
  --home-accent: var(--kline-admin-accent, #e51b13);
  --home-line: var(--kline-admin-line, #e5e4e2);
  --home-edge: clamp(16px, 3.3vw, 56px);
  --home-indent: clamp(12px, 3.08vw, 52px);
  --home-value: clamp(42px, 4.23vw, 70px);
  --home-label: clamp(20px, 1.86vw, 32px);
  max-width: 1664px;
  min-height: 100%;
  margin: 0 auto;
  padding: 0 var(--home-edge) 56px;
  box-sizing: border-box;
  color: var(--home-ink);
  overflow-wrap: anywhere;
}
.home-hero {
  position: relative;
  isolation: isolate;
  display: flex;
  align-items: center;
  min-height: clamp(154px, 14.54vw, 242px);
  padding-block: 22px;
  box-sizing: border-box;

  &__title {
    font-size: clamp(26px, 2.72vw, 46px);
    font-weight: 700;
    letter-spacing: 0.045em;
    line-height: 1.28;
    color: inherit;
    margin: 0 0 clamp(18px, 2vw, 34px) 1%;
    max-width: 48%;
    text-wrap: balance;
  }
  &__art {
    position: absolute;
    right: -0.42%;
    bottom: 9%;
    width: 67.95%;
    height: auto;
    pointer-events: none;
    user-select: none;
    z-index: -1;
  }
}
.home :deep(.home-section-title) {
  display: flex;
  align-items: center;
  gap: clamp(10px, 1.32vw, 22px);
  font-size: clamp(23px, 2.38vw, 40px);
  line-height: 1.28;
  letter-spacing: 0.055em;
  font-weight: 700;
  margin: 0;
  color: var(--home-ink);
  &::before {
    content: '';
    flex: none;
    width: 1.15em;
    height: 0.17em;
    background: var(--home-accent);
    transform: translateY(-0.035em);
  }
}
.home :deep(.home-monitor),
.home :deep(.home-ranking) {
  margin-top: clamp(32px, 3.3vw, 56px);
}
.home :deep(.home-section-header) {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
}
.home :deep(.home-filters) {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  max-width: 100%;
  gap: clamp(10px, 2.1vw, 32px);
  .el-select {
    min-width: 0;
    width: clamp(160px, 14.1vw, 232px);
  }
  .home-agent-filter {
    width: clamp(174px, 15.1vw, 250px);
  }
  .el-select__wrapper {
    min-height: clamp(36px, 2.85vw, 46px);
    padding: 4px clamp(12px, 1.18vw, 20px);
    font-size: clamp(15px, 1.29vw, 21px);
    font-weight: 500;
    border-radius: 5px;
  }
  .el-select__placeholder:not(.is-transparent),
  .el-select__caret {
    color: var(--home-ink);
  }
  .el-select__caret {
    font-size: 1em;
  }
  .el-date-editor {
    width: 310px;
    flex: auto;
    min-width: 0;
    max-width: 100%;
    box-sizing: border-box;
  }
}
@media (max-width: 960px) {
  .home {
    --home-label: 21px;
    --home-indent: clamp(16px, 4vw, 32px);
  }
  .home-hero {
    min-height: 140px;
    &__title {
      max-width: 56%;
      font-size: clamp(23px, 3vw, 28px);
    }
    &__art {
      width: 59%;
    }
  }
}
@media (max-width: 680px) {
  .home {
    --home-label: clamp(17px, 4.3vw, 21px);
    --home-value: clamp(35px, 8vw, 45px);
  }
  .home-hero {
    display: block;
    padding: 26px 0 20px;
    min-height: 0;
    &__title {
      max-width: 100%;
      margin: 0;
      font-size: clamp(20px, 5.6vw, 28px);
    }
    &__art {
      position: static;
      display: block;
      width: 100%;
      margin-top: 12px;
    }
  }
  .home :deep(.home-filters) {
    width: 100%;
    gap: 10px;
    .el-select {
      flex: 1 1 0;
      width: auto;
    }
    .el-select__wrapper {
      padding-inline: 10px;
    }
    .el-date-editor {
      order: 1;
      flex: 0 0 100%;
    }
  }
}
</style>
